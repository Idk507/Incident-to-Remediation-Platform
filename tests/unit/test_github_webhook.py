"""Signed GitHub Actions webhook verification and replay contract tests."""

import hashlib
import hmac
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from itr_api.database import get_session
from itr_api.errors import ApiError
from itr_api.github_webhook import router, verify_signature
from itr_api.models import AuditEvent, Base, Incident, OutboxEvent, Repository, Tenant
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_signature_is_bound_to_exact_raw_body() -> None:
    body = b'{"x":1}'
    signature = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    assert verify_signature("test-secret", body, signature)
    assert not verify_signature("test-secret", body + b" ", signature)
    assert not verify_signature("test-secret", body, "sha1=" + signature[7:])


async def test_workflow_failure_is_signed_scoped_and_idempotent(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'github.db'}"
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tenant_id = uuid4()
    async with sessions() as session:
        session.add_all(
            [
                Tenant(id=tenant_id, name="Webhook tenant"),
                Repository(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    provider="github",
                    owner="example",
                    name="app",
                    external_id="101",
                ),
            ]
        )
        await session.commit()
    app = FastAPI()
    app.include_router(router)

    @app.exception_handler(ApiError)
    async def handle_error(request, error: ApiError):
        from fastapi.responses import JSONResponse

        return JSONResponse({"code": error.code}, status_code=error.status_code)

    async def override_session():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    monkeypatch.setenv("ITR_GITHUB_WEBHOOK_SECRET", "local-test-secret")
    body = (
        b'{"action":"completed","workflow_run":{"id":42,"name":"tests",'
        b'"conclusion":"failure","html_url":"https://github.test/run/42",'
        b'"head_sha":"abcdef"},"repository":{"id":101,"full_name":"example/app"}}'
    )
    signature = "sha256=" + hmac.new(b"local-test-secret", body, hashlib.sha256).hexdigest()
    headers = {
        "X-Hub-Signature-256": signature,
        "X-GitHub-Event": "workflow_run",
        "X-GitHub-Delivery": "delivery-42",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/v1/webhooks/github/workflow_run", content=body, headers=headers
        )
        duplicate = await client.post(
            "/api/v1/webhooks/github/workflow_run", content=body, headers=headers
        )
        replay = await client.post(
            "/api/v1/webhooks/github/workflow_run",
            content=body,
            headers={**headers, "X-GitHub-Delivery": "different-delivery-id"},
        )
        oversized = await client.post(
            "/api/v1/webhooks/github/workflow_run",
            content=b"x" * (1_048_577),
            headers=headers,
        )
    assert created.status_code == 201
    assert duplicate.status_code == 200
    assert duplicate.json()["incident_id"] == created.json()["incident_id"]
    assert replay.status_code == 200
    assert replay.json()["incident_id"] == created.json()["incident_id"]
    assert oversized.status_code == 413
    async with sessions() as session:
        incidents = list((await session.scalars(select(Incident))).all())
        audit_actions = list(await session.scalars(select(AuditEvent.action)))
        outbox_events = list(await session.scalars(select(OutboxEvent.event_type)))
    assert len(incidents) == 1
    assert incidents[0].tenant_id == tenant_id
    assert incidents[0].source == "github_actions"
    assert audit_actions == ["GITHUB_WORKFLOW_FAILURE_INGESTED"]
    assert outbox_events == ["incident.github_workflow_failed"]
    await engine.dispose()
