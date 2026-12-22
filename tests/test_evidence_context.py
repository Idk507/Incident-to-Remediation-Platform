"""SQLite contract tests for bounded, tenant-scoped evidence context."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from itr_api.evidence_context import assess_evidence_coverage, build_evidence_context
from itr_api.models import (
    Base,
    Evidence,
    Hypothesis,
    HypothesisEvidence,
    Incident,
    Investigation,
    Tenant,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_builder_keeps_provenance_links_and_tenant_scope(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'evidence.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tenant_id, other_tenant = uuid4(), uuid4()
    investigation_id, other_investigation = uuid4(), uuid4()
    evidence_id, hypothesis_id = uuid4(), uuid4()
    async with sessions() as session:
        session.add_all(
            [Tenant(id=tenant_id, name="Evidence tenant"), Tenant(id=other_tenant, name="Other")]
        )
        for iid, tid in ((investigation_id, tenant_id), (other_investigation, other_tenant)):
            incident_id = uuid4()
            session.add(
                Incident(
                    id=incident_id,
                    tenant_id=tid,
                    source="test",
                    external_id=str(iid),
                    title="Fixture",
                    description="Bounded",
                    severity="HIGH",
                    status="OPEN",
                    environment="test",
                    detected_at=datetime.now(UTC),
                    idempotency_key=str(iid),
                    request_hash="hash",
                )
            )
            session.add(
                Investigation(
                    id=iid,
                    tenant_id=tid,
                    incident_id=incident_id,
                    objective="Test evidence",
                    status="COMPLETED",
                    created_by=uuid4(),
                )
            )
        session.add(
            Evidence(
                id=evidence_id,
                tenant_id=tenant_id,
                investigation_id=investigation_id,
                source_type="incident",
                source_ref="incident:fixture",
                content_hash="a" * 64,
                excerpt="Observed error: database timeout.",
                observed_at=datetime.now(UTC),
            )
        )
        session.add(
            Hypothesis(
                id=hypothesis_id,
                tenant_id=tenant_id,
                investigation_id=investigation_id,
                statement="Database saturation caused the timeout.",
                confidence=0.7,
            )
        )
        session.add(
            HypothesisEvidence(
                hypothesis_id=hypothesis_id,
                evidence_id=evidence_id,
                supports=True,
            )
        )
        await session.commit()

    async with sessions() as session:
        result = await build_evidence_context(
            session, tenant_id=tenant_id, investigation_id=investigation_id, max_bytes=2_000
        )
        isolated = await build_evidence_context(
            session, tenant_id=other_tenant, investigation_id=investigation_id
        )
    assert "untrusted_evidence" in result
    assert "incident:fixture" in result
    assert str(evidence_id) in result and str(hypothesis_id) in result
    assert '"supports":true' in result
    assert "INSUFFICIENT_EVIDENCE" in result
    assert '"evidence":[]' in isolated and '"hypotheses":[]' in isolated
    await engine.dispose()


def test_hypothesis_requires_support_and_contradiction() -> None:
    assert assess_evidence_coverage([]) == "INSUFFICIENT_EVIDENCE"
    assert assess_evidence_coverage([True]) == "INSUFFICIENT_EVIDENCE"
    assert assess_evidence_coverage([False]) == "INSUFFICIENT_EVIDENCE"
    assert assess_evidence_coverage([True, False]) == "EVIDENCE_REVIEW_REQUIRED"


@pytest.mark.asyncio
async def test_context_builder_enforces_byte_limit_and_minimum(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine)
    async with sessions() as session:
        with pytest.raises(ValueError, match="at least 256"):
            await build_evidence_context(
                session, tenant_id=uuid4(), investigation_id=uuid4(), max_bytes=64
            )
        context = await build_evidence_context(
            session, tenant_id=uuid4(), investigation_id=uuid4(), max_bytes=256
        )
    assert len(context.encode()) <= 256
    await engine.dispose()
