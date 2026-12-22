"""Incident API, tenant isolation, and deterministic workflow tests."""

import asyncio
import os
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from itr_api.main import create_app
from itr_api.models import (
    AuditEvent,
    Base,
    Incident,
    IncidentTransition,
    Investigation,
    InvestigationEvent,
    OutboxEvent,
    Tenant,
    User,
)
from itr_api.settings import Settings
from sqlalchemy import func, select

TENANT_ID = UUID("ef940dc0-0a00-4df2-855d-878467e6f61a")
ACTOR_ID = UUID("4d917093-596e-4652-9d4e-70b54b0e0ae1")
HEADERS = {"X-Tenant-ID": str(TENANT_ID), "X-Actor-ID": str(ACTOR_ID)}


def payload(**overrides: object) -> dict[str, object]:
    """Create a minimal valid external incident payload."""
    result: dict[str, object] = {
        "source": "unit-test",
        "external_id": f"run-{uuid4()}",
        "title": "Checkout workflow failed",
        "description": "The integration test failed.",
        "severity": "HIGH",
        "environment": "test",
        "detected_at": datetime.now(UTC).isoformat(),
    }
    result.update(overrides)
    return result


async def create_test_app(tmp_path):
    """Create an isolated app and seed its tenant record."""
    app = create_app(
        Settings(env="development", database_url=f"sqlite+aiosqlite:///{tmp_path / 'incidents.db'}")
    )
    async with app.state.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with app.state.session_factory() as session:
        session.add(Tenant(id=TENANT_ID, name="Test tenant"))
        await session.commit()
    return app


@pytest.mark.asyncio
async def test_incident_create_replay_and_tenant_list(tmp_path) -> None:
    """Ingestion is idempotent and list results remain within one tenant."""
    app = await create_test_app(tmp_path)
    body = payload(external_id="workflow-88")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(
            "/api/v1/incidents", json=body, headers={**HEADERS, "Idempotency-Key": "request-1"}
        )
        replay = await client.post(
            "/api/v1/incidents", json=body, headers={**HEADERS, "Idempotency-Key": "request-1"}
        )
        natural_duplicate = await client.post(
            "/api/v1/incidents", json=body, headers={**HEADERS, "Idempotency-Key": "request-2"}
        )
        listing = await client.get("/api/v1/incidents", headers=HEADERS)

    assert first.status_code == 201
    assert replay.status_code == 200
    assert natural_duplicate.status_code == 200
    assert first.json()["id"] == replay.json()["id"] == natural_duplicate.json()["id"]
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["status"] == "OPEN"
    async with app.state.session_factory() as session:
        outbox_count = await session.scalar(select(func.count()).select_from(OutboxEvent))
    assert outbox_count == 1
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_codex_investigation_is_authorized_and_persisted(tmp_path) -> None:
    """Application owns investigation state and tenant-scoped SSE event replay."""
    app = await create_test_app(tmp_path)
    app.state.codex_manager.workspace = tmp_path.resolve()

    class FakeManager:
        workspace = tmp_path.resolve()

        async def ensure_ready(self):
            return None

        async def start(
            self, *, investigation_id, tenant_id, objective, incident_context, **_kwargs
        ):
            assert objective == "Find likely cause and safe checks"
            assert "Checkout workflow failed" in incident_context
            async with app.state.session_factory() as session:
                record = await session.get(Investigation, investigation_id)
                assert record is not None and record.tenant_id == tenant_id
                record.status = "COMPLETED"
                record.codex_thread_id = "thread-poc-1"
                record.codex_turn_id = "turn-poc-1"
                record.codex_runtime_version = "test-runtime"
                record.summary = "Likely flaky dependency."
                record.completed_at = datetime.now(UTC)
                session.add(
                    InvestigationEvent(
                        tenant_id=tenant_id,
                        investigation_id=investigation_id,
                        sequence=1,
                        event_type="item.agentMessage.delta",
                        payload={"delta": "Likely flaky dependency."},
                    )
                )
                session.add(
                    AuditEvent(
                        tenant_id=tenant_id,
                        actor_id=ACTOR_ID,
                        action="INVESTIGATION_COMPLETED",
                        resource_type="investigation",
                        resource_id=investigation_id,
                        correlation_id="fake-codex-thread",
                        details={"status": "COMPLETED"},
                    )
                )
                session.add(
                    OutboxEvent(
                        tenant_id=tenant_id,
                        aggregate_type="investigation",
                        aggregate_id=investigation_id,
                        event_type="investigation.completed",
                        payload={"thread_id": "thread-poc-1"},
                    )
                )
                await session.commit()
            return "thread-poc-1"

    app.state.codex_manager = FakeManager()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/v1/incidents",
            json=payload(),
            headers={**HEADERS, "Idempotency-Key": "investigation-fixture"},
        )
        incident_id = created.json()["id"]
        response = await client.post(
            f"/api/v1/incidents/{incident_id}/investigations",
            json={"objective": "Find likely cause and safe checks"},
            headers=HEADERS,
        )

        status_response = await client.get(
            f"/api/v1/investigations/{response.json()['id']}", headers=HEADERS
        )
        events_response = await client.get(
            f"/api/v1/investigations/{response.json()['id']}/events", headers=HEADERS
        )
        replay_response = await client.get(
            f"/api/v1/investigations/{response.json()['id']}/events?after=1", headers=HEADERS
        )

    assert response.status_code == 202
    assert response.json()["status"] == "COMPLETED"
    assert response.json()["codex_thread_id"] == "thread-poc-1"
    assert status_response.json()["codex_turn_id"] == "turn-poc-1"
    assert response.json()["summary"] == "Likely flaky dependency."
    assert "Likely flaky dependency." in events_response.text
    assert "thread.started" not in replay_response.text
    async with app.state.session_factory() as session:
        audit_actions = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_type == "investigation")
            )
        )
        event_types = list(
            await session.scalars(
                select(OutboxEvent.event_type).where(OutboxEvent.aggregate_type == "investigation")
            )
        )
    assert audit_actions == ["INVESTIGATION_STARTED", "INVESTIGATION_COMPLETED"]
    assert event_types == ["investigation.started", "investigation.completed"]
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_incident_rejects_idempotency_key_reuse_with_different_body(tmp_path) -> None:
    """One idempotency key cannot identify two different payloads."""
    app = await create_test_app(tmp_path)
    headers = {**HEADERS, "Idempotency-Key": "request-reused"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/api/v1/incidents", json=payload(), headers=headers)
        conflict = await client.post(
            "/api/v1/incidents", json=payload(title="Different request"), headers=headers
        )

    assert first.status_code == 201
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_duplicate_ingestion_returns_one_incident(tmp_path) -> None:
    """Concurrent deliveries of one external incident converge on one record."""
    app = await create_test_app(tmp_path)
    body = payload(external_id="concurrent-run-9")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        responses = await asyncio.gather(
            client.post(
                "/api/v1/incidents", json=body, headers={**HEADERS, "Idempotency-Key": "race-a"}
            ),
            client.post(
                "/api/v1/incidents", json=body, headers={**HEADERS, "Idempotency-Key": "race-b"}
            ),
        )

    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    async with app.state.session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(Incident))
    assert count == 1
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_status_updates_are_serialized_on_postgres() -> None:
    """Row locking serializes concurrent state transitions on PostgreSQL."""
    database_url = os.getenv("ITR_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set ITR_TEST_DATABASE_URL to run PostgreSQL concurrency coverage.")
    tenant_id = uuid4()
    actor_id = uuid4()
    app = create_app(Settings(env="development", database_url=database_url))
    headers = {"X-Tenant-ID": str(tenant_id), "X-Actor-ID": str(actor_id)}
    async with app.state.session_factory() as session:
        session.add(Tenant(id=tenant_id, name="Concurrency test tenant"))
        await session.commit()
    incident_id: str | None = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/api/v1/incidents",
                json=payload(external_id=f"concurrent-transition-{tenant_id}"),
                headers={**headers, "Idempotency-Key": f"concurrent-transition-{tenant_id}"},
            )
            assert created.status_code == 201
            incident_id = created.json()["id"]
            responses = await asyncio.gather(
                client.post(
                    f"/api/v1/incidents/{incident_id}/transitions",
                    json={"new_status": "TRIAGING", "reason": "Concurrent triage."},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/incidents/{incident_id}/transitions",
                    json={"new_status": "CANCELLED", "reason": "Concurrent cancel."},
                    headers=headers,
                ),
            )
            current = await client.get(f"/api/v1/incidents/{incident_id}", headers=headers)
        codes = [response.status_code for response in responses]
        assert all(code in {200, 409} for code in codes)
        assert 200 in codes
        assert current.json()["status"] == "CANCELLED"
    finally:
        async with app.state.session_factory() as session:
            tenant = await session.get(Tenant, tenant_id)
            if tenant is not None:
                await session.delete(tenant)
                await session.commit()
        await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_incident_lookup_and_transition_are_tenant_scoped_and_audited(tmp_path) -> None:
    """Cross-tenant reads are hidden and valid transitions persist audit rows."""
    app = await create_test_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/v1/incidents",
            json=payload(),
            headers={**HEADERS, "Idempotency-Key": "request-transition"},
        )
        incident_id = created.json()["id"]
        changed = await client.post(
            f"/api/v1/incidents/{incident_id}/transitions",
            json={"new_status": "TRIAGING", "reason": "On-call started triage."},
            headers=HEADERS,
        )
        invalid = await client.post(
            f"/api/v1/incidents/{incident_id}/transitions",
            json={"new_status": "RESOLVED", "reason": "Skip required stages."},
            headers=HEADERS,
        )
        other_tenant = await client.get(
            f"/api/v1/incidents/{incident_id}",
            headers={"X-Tenant-ID": str(uuid4()), "X-Actor-ID": str(ACTOR_ID)},
        )
        after_rejection = await client.get(f"/api/v1/incidents/{incident_id}", headers=HEADERS)

    assert changed.status_code == 200
    assert changed.json()["status"] == "TRIAGING"
    assert invalid.status_code == 409
    assert other_tenant.status_code == 404
    assert after_rejection.json()["status"] == "TRIAGING"
    async with app.state.session_factory() as session:
        transition_count = await session.scalar(
            select(func.count()).select_from(IncidentTransition)
        )
        audit_count = await session.scalar(select(func.count()).select_from(AuditEvent))
        outbox_count = await session.scalar(select(func.count()).select_from(OutboxEvent))
    assert transition_count == 1
    assert audit_count == 3
    assert outbox_count == 2
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_development_auth_is_required_and_disabled_outside_development(tmp_path) -> None:
    """The development header adapter cannot be used in test/staging/production."""
    app = create_app(
        Settings(env="production", database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod.db'}")
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/incidents", headers=HEADERS)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "OIDC_AUTHENTICATION_NOT_CONFIGURED"
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_development_identity_requires_both_ids(tmp_path) -> None:
    """Development routes reject missing tenant or actor context."""
    app = await create_test_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/incidents", headers={"X-Tenant-ID": str(TENANT_ID)})

    assert response.status_code == 401
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_oidc_token_maps_to_tenant_membership_and_role(tmp_path) -> None:
    """Verified OIDC identity maps through stored tenant membership."""
    issuer = "https://identity.example.test/"
    app = create_app(
        Settings(
            env="production",
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'oidc.db'}",
            oidc_issuer=issuer,
            oidc_audience="itr-api",
            oidc_jwks_url=f"{issuer}.well-known/jwks.json",
        )
    )
    async with app.state.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with app.state.session_factory() as session:
        session.add(Tenant(id=TENANT_ID, name="OIDC test tenant"))
        session.add(
            User(
                tenant_id=TENANT_ID,
                external_subject="oidc-user-17",
                email="engineer@example.test",
                role="SRE",
            )
        )
        await session.commit()

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        {
            "sub": "oidc-user-17",
            "tenant_id": str(TENANT_ID),
            "iss": issuer,
            "aud": "itr-api",
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "unit-test-key"},
    )

    class FakeJwks:
        """Supply a test signing key without network access."""

        def get_signing_key_from_jwt(self, _token: str):
            return type("SigningKey", (), {"key": private_key.public_key()})()

    app.state.oidc_jwks = FakeJwks()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/v1/incidents",
            json=payload(),
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "oidc-request"},
        )

    assert created.status_code == 201
    assert created.json()["tenant_id"] == str(TENANT_ID)

    expired_token = jwt.encode(
        {
            "sub": "oidc-user-17",
            "tenant_id": str(TENANT_ID),
            "iss": issuer,
            "aud": "itr-api",
            "iat": int(time.time()) - 120,
            "exp": int(time.time()) - 60,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "unit-test-key"},
    )
    unknown_tenant_token = jwt.encode(
        {
            "sub": "oidc-user-17",
            "tenant_id": str(uuid4()),
            "iss": issuer,
            "aud": "itr-api",
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "unit-test-key"},
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        expired = await client.get(
            "/api/v1/incidents", headers={"Authorization": f"Bearer {expired_token}"}
        )
        bad_signature = await client.get(
            "/api/v1/incidents", headers={"Authorization": f"Bearer {token}x"}
        )
        unknown_tenant = await client.get(
            "/api/v1/incidents", headers={"Authorization": f"Bearer {unknown_tenant_token}"}
        )
    assert expired.status_code == 401
    assert bad_signature.status_code == 401
    assert unknown_tenant.status_code == 403

    async with app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.external_subject == "oidc-user-17"))
        assert user is not None
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        denied_approval = await client.post(
            f"/api/v1/incidents/{created.json()['id']}/transitions",
            json={"new_status": "APPROVED", "reason": "Engineer cannot approve."},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert denied_approval.status_code == 403
    async with app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.external_subject == "oidc-user-17"))
        assert user is not None
        user.role = "VIEWER"
        await session.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        listed = await client.get("/api/v1/incidents", headers={"Authorization": f"Bearer {token}"})
        denied = await client.post(
            "/api/v1/incidents",
            json=payload(),
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "viewer-write"},
        )
    assert listed.status_code == 200
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "INSUFFICIENT_ROLE"
    assert user is not None and user.role == "VIEWER"
    async with app.state.session_factory() as session:
        denial = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "AUTHORIZATION_DENIED")
        )
    assert denial is not None and denial.actor_id == user.id
    await app.state.engine.dispose()
