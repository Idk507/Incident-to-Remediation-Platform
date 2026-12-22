"""Tenant-scoped Codex MCP tool contract tests."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from itr_api.mcp_server import (
    inspect_workspace_files,
    scoped_ci_snapshot,
    scoped_incident_snapshot,
    scoped_observability_snapshot,
    search_incident_knowledge,
)
from itr_api.models import AuditEvent, Base, Evidence, Incident, Investigation, Tenant
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_ID = UUID("87719469-7a7b-4383-879b-3269833cc9c5")
INCIDENT_ID = UUID("13e26789-00a1-4d07-98e5-43ad22116c33")
INVESTIGATION_ID = UUID("ef929e0e-b0eb-4d01-9dc2-9f3e0494fbe4")


@pytest.mark.asyncio
async def test_mcp_tool_scope_is_fixed_to_investigation_tenant(tmp_path: Path) -> None:
    """MCP evidence lookup only returns the incident linked to its tenant-scoped investigation."""
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'mcp.db'}"
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    actor_id = uuid4()
    async with sessions() as session:
        session.add(Tenant(id=TENANT_ID, name="MCP test"))
        session.add(
            Incident(
                id=INCIDENT_ID,
                tenant_id=TENANT_ID,
                source="fixture",
                external_id="fixture-1",
                title="Fixture incident",
                description="Bounded evidence.",
                severity="HIGH",
                status="OPEN",
                environment="test",
                detected_at=datetime.now(UTC),
                idempotency_key="mcp-fixture",
                request_hash="hash",
            )
        )
        session.add(
            Investigation(
                id=INVESTIGATION_ID,
                tenant_id=TENANT_ID,
                incident_id=INCIDENT_ID,
                objective="Inspect incident fixture",
                status="CREATED",
                created_by=actor_id,
            )
        )
        await session.commit()

    result = await scoped_incident_snapshot(database_url, TENANT_ID, INVESTIGATION_ID)
    wrong_tenant = await scoped_incident_snapshot(database_url, uuid4(), INVESTIGATION_ID)
    assert result["id"] == str(INCIDENT_ID)
    assert result["title"] == "Fixture incident"
    assert wrong_tenant == {"error": "Investigation unavailable in this tenant."}
    async with sessions() as session:
        audit = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "MCP_INCIDENT_EVIDENCE_READ")
        )
    assert audit is not None
    assert audit.actor_id == actor_id
    assert audit.resource_id == INCIDENT_ID
    ci_incident_id, ci_investigation_id = uuid4(), uuid4()
    async with sessions() as session:
        session.add(
            Incident(
                id=ci_incident_id,
                tenant_id=TENANT_ID,
                source="github_actions",
                external_id="repo-101:run-42",
                title="CI failed",
                description="Signed GitHub workflow failed.",
                severity="HIGH",
                status="OPEN",
                environment="ci",
                detected_at=datetime.now(UTC),
                idempotency_key="ci-101-42",
                request_hash="hash-ci",
                metadata_json={"repository": "example/app", "run_id": 42, "head_sha": "a" * 40},
            )
        )
        session.add(
            Investigation(
                id=ci_investigation_id,
                tenant_id=TENANT_ID,
                incident_id=ci_incident_id,
                objective="Inspect signed CI failure",
                status="COMPLETED",
                created_by=actor_id,
            )
        )
        session.add(
            Evidence(
                tenant_id=TENANT_ID,
                investigation_id=ci_investigation_id,
                source_type="observability",
                source_ref="trace:checkout:abc",
                content_hash="b" * 64,
                excerpt="HTTP 500: checkout database timeout.",
                observed_at=datetime.now(UTC),
            )
        )
        await session.commit()
    ci_result = await scoped_ci_snapshot(database_url, TENANT_ID, ci_investigation_id)
    assert ci_result["run_id"] == 42
    assert ci_result["head_sha"] == "a" * 40
    assert await scoped_ci_snapshot(database_url, uuid4(), ci_investigation_id) == {
        "error": "No scoped GitHub Actions evidence is available."
    }
    observability = await scoped_observability_snapshot(
        database_url,
        TENANT_ID,
        ci_investigation_id,
    )
    assert len(observability) == 1
    assert observability[0]["source_ref"] == "trace:checkout:abc"
    assert await scoped_observability_snapshot(database_url, uuid4(), ci_investigation_id) == []
    await engine.dispose()


@pytest.mark.asyncio
async def test_knowledge_tool_reads_only_bounded_workspace_docs(tmp_path, monkeypatch) -> None:
    """Knowledge lookup is local, bounded, and does not accept a filesystem path."""
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    (knowledge / "runbook.md").write_text(
        "Check checkout traces before assigning cause.", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("Read-only fixture evidence.", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=must-not-be-read", encoding="utf-8")
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'knowledge.db'}"
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    investigation_id, incident_id, actor_id = uuid4(), uuid4(), uuid4()
    async with sessions() as session:
        session.add(Tenant(id=TENANT_ID, name="Knowledge tenant"))
        session.add(
            Incident(
                id=incident_id,
                tenant_id=TENANT_ID,
                source="test",
                external_id="knowledge-1",
                title="Knowledge fixture",
                description="Test only.",
                severity="LOW",
                status="OPEN",
                environment="test",
                detected_at=datetime.now(UTC),
                idempotency_key="knowledge-1",
                request_hash="hash",
            )
        )
        session.add(
            Investigation(
                id=investigation_id,
                tenant_id=TENANT_ID,
                incident_id=incident_id,
                objective="Search the local knowledge fixture",
                status="RUNNING",
                created_by=actor_id,
            )
        )
        await session.commit()
    monkeypatch.setenv("ITR_KNOWLEDGE_ROOT", str(knowledge))
    monkeypatch.setenv("ITR_DATABASE_URL", database_url)
    monkeypatch.setenv("ITR_MCP_TENANT_ID", str(TENANT_ID))
    monkeypatch.setenv("ITR_MCP_INVESTIGATION_ID", str(investigation_id))
    monkeypatch.setenv("ITR_CODEX_WORKSPACE", str(tmp_path))
    result = await search_incident_knowledge("checkout traces")
    assert "runbook.md" in result
    assert "Check checkout traces" in result
    file_result = await inspect_workspace_files(["README.md", ".env", "../outside.md"])
    assert "Read-only fixture evidence." in file_result
    assert "must-not-be-read" not in file_result
    async with sessions() as session:
        audit = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "MCP_KNOWLEDGE_SEARCH")
        )
    assert audit is not None
    assert audit.actor_id == actor_id
    async with sessions() as session:
        file_audit = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "MCP_WORKSPACE_FILES_READ")
        )
    assert file_audit is not None
    assert file_audit.actor_id == actor_id
    await engine.dispose()
