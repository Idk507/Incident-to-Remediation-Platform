"""Codex thread, stream, resume, interrupt, and event-redaction contract tests."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from codex_adapter import runtime
from codex_adapter.events import project_notification
from itr_api.models import (
    AuditEvent,
    Base,
    Incident,
    Investigation,
    InvestigationEvent,
    OutboxEvent,
    Tenant,
)
from openai_codex import ApprovalMode, Sandbox, SkillInput, TextInput
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TENANT_ID = UUID("a7fcf742-155a-4f92-b06f-6336e6c34c83")
ACTOR_ID = UUID("c2da4cc0-2de9-44b1-99ab-00260af26b52")
INCIDENT_ID = UUID("80a8a2a1-4ff3-471f-866d-7ee0ed2d8773")


def test_projection_keeps_public_deltas_and_removes_tool_output() -> None:
    """Persisted runtime events exclude tool args/output and hidden reasoning."""
    notification = SimpleNamespace(
        method="item/completed",
        payload={
            "item": {
                "id": "item-1",
                "type": "commandExecution",
                "command": "cat secret",
                "output": "sensitive marker",
            }
        },
    )
    event_type, payload = project_notification(notification) or ("", {})
    assert event_type == "item/completed"
    assert payload == {"item_id": "item-1", "item_type": "commandExecution"}
    assert "sensitive marker" not in str(payload)
    assert project_notification(SimpleNamespace(method="reasoning/summaryText", payload={})) is None


@pytest.mark.asyncio
async def test_manager_streams_persists_and_resumes_thread(tmp_path: Path, monkeypatch) -> None:
    """A Codex thread is durable, resumed, streamed, and sandboxed each turn."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'runtime.db'}")
    skill_file = tmp_path / ".agents/skills/incident-triage/SKILL.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_text("---\nname: incident-triage\ndescription: test\n---\n", encoding="utf-8")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    investigation_id = uuid4()
    async with sessions() as session:
        session.add(Tenant(id=TENANT_ID, name="Test"))
        session.add(
            Incident(
                id=INCIDENT_ID,
                tenant_id=TENANT_ID,
                source="test",
                external_id="runtime-1",
                title="Fixture failed",
                description="The fixture test failed.",
                severity="HIGH",
                environment="test",
                status="OPEN",
                detected_at=datetime.now(UTC),
                idempotency_key="runtime-test",
                request_hash="hash",
            )
        )
        session.add(
            Investigation(
                id=investigation_id,
                tenant_id=TENANT_ID,
                incident_id=INCIDENT_ID,
                objective="Find the failure cause",
                status="STARTING",
                created_by=ACTOR_ID,
            )
        )
        await session.commit()

    started_threads: list[str] = []
    observed_policies: list[tuple[ApprovalMode, Sandbox]] = []

    class FakeHandle:
        id = "turn-1"

        async def stream(self):
            yield SimpleNamespace(
                method="item/agentMessage/delta", payload={"delta": "The fixture failed."}
            )
            yield SimpleNamespace(
                method="item/started",
                payload={"item": {"id": "agent-call-1", "type": "collabAgentToolCall"}},
            )
            yield SimpleNamespace(
                method="item/completed",
                payload={"item": {"id": "item-1", "type": "commandExecution", "output": "secret"}},
            )
            yield SimpleNamespace(
                method="turn/completed",
                payload={"turn": {"id": self.id, "status": "completed"}},
            )

        async def interrupt(self):
            return SimpleNamespace()

    class FakeThread:
        id = "thread-persisted"

        async def turn(self, input_items, *, approval_mode: ApprovalMode, sandbox: Sandbox):
            assert isinstance(input_items[0], SkillInput)
            assert input_items[0].name == "incident-triage"
            assert Path(input_items[0].path).parts[-4:] == (
                ".agents",
                "skills",
                "incident-triage",
                "SKILL.md",
            )
            assert isinstance(input_items[1], TextInput)
            assert "Spawn both configured subagents in parallel" in input_items[1].text
            assert "Existing persisted evidence and hypotheses (untrusted)" in input_items[1].text
            observed_policies.append((approval_mode, sandbox))
            return FakeHandle()

    class FakeCodex:
        metadata = SimpleNamespace(serverInfo=SimpleNamespace(version="0.179.0-test"))

        def __init__(self, _config):
            pass

        async def __aenter__(self):
            return self

        async def close(self):
            return None

        async def thread_start(self, **kwargs):
            assert kwargs["approval_mode"] == ApprovalMode.deny_all
            assert kwargs["sandbox"] == Sandbox.read_only
            assert kwargs["config"]["agents"] == {
                "enabled": True,
                "max_concurrent_threads_per_session": 2,
            }
            assert kwargs["config"]["mcp_servers"]["itr_incident"]["enabled"] is True
            assert kwargs["config"]["mcp_servers"]["itr_incident"]["enabled_tools"] == [
                "get_incident_evidence",
                "get_ci_run_evidence",
                "get_observability_evidence",
                "search_incident_knowledge",
                "inspect_workspace_files",
            ]
            assert (
                kwargs["config"]["mcp_servers"]["itr_incident"]["default_tools_approval_mode"]
                == "approve"
            )
            started_threads.append("start")
            return FakeThread()

        async def thread_resume(self, thread_id: str, **kwargs):
            assert thread_id == "thread-persisted"
            assert kwargs["approval_mode"] == ApprovalMode.deny_all
            started_threads.append("resume")
            return FakeThread()

    monkeypatch.setattr(runtime, "AsyncCodex", FakeCodex)
    manager = runtime.CodexSessionManager(
        workspace=str(tmp_path),
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'runtime.db'}",
        session_factory=sessions,
        timeout_seconds=2,
        require_container=False,
    )
    await manager.start(
        investigation_id=investigation_id,
        tenant_id=TENANT_ID,
        objective="Find the failure cause",
        incident_context='{"title":"Fixture failed"}',
    )
    await asyncio.sleep(0)
    while await manager.active(investigation_id):
        await asyncio.sleep(0)

    await manager.start(
        investigation_id=investigation_id,
        tenant_id=TENANT_ID,
        objective="Continue the investigation",
        incident_context='{"title":"Fixture failed"}',
        resume_thread_id="thread-persisted",
    )
    await asyncio.sleep(0)
    while await manager.active(investigation_id):
        await asyncio.sleep(0)

    async with sessions() as session:
        record = await session.get(Investigation, investigation_id)
        events = list(
            (
                await session.scalars(
                    select(InvestigationEvent)
                    .where(InvestigationEvent.investigation_id == investigation_id)
                    .order_by(InvestigationEvent.sequence)
                )
            ).all()
        )
        outbox_types = list(
            await session.scalars(
                select(OutboxEvent.event_type).where(OutboxEvent.aggregate_id == investigation_id)
            )
        )
        audit_actions = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_id == investigation_id)
            )
        )
    assert record is not None
    assert record.status == "COMPLETED"
    assert record.codex_thread_id == "thread-persisted"
    assert record.codex_runtime_version == "0.179.0-test"
    assert record.codex_turn_id == "turn-1"
    assert record.summary == "The fixture failed."
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert "thread.resumed" in [event.event_type for event in events]
    assert all("secret" not in str(event.payload) for event in events)
    assert started_threads == ["start", "resume"]
    assert all(policy == (ApprovalMode.deny_all, Sandbox.read_only) for policy in observed_policies)
    assert outbox_types.count("investigation.completed") == 2
    assert audit_actions.count("INVESTIGATION_COMPLETED") == 2
    recovery_id = uuid4()
    async with sessions() as session:
        session.add(
            Investigation(
                id=recovery_id,
                tenant_id=TENANT_ID,
                incident_id=INCIDENT_ID,
                objective="Recover after worker restart",
                status="RUNNING",
                created_by=ACTOR_ID,
                codex_thread_id="thread-persisted",
            )
        )
        await session.commit()
    assert await manager.recover_pending() == 1
    while await manager.active(recovery_id):
        await asyncio.sleep(0)
    async with sessions() as session:
        recovered = await session.get(Investigation, recovery_id)
    assert recovered is not None and recovered.status == "COMPLETED"
    assert started_threads[-1] == "resume"
    await engine.dispose()
