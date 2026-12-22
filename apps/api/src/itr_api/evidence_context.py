"""Bounded, tenant-scoped evidence and hypothesis context for Codex turns."""

import json
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from itr_api.models import Evidence, Hypothesis, HypothesisEvidence

DEFAULT_CONTEXT_BYTES = 16_384
MAX_EVIDENCE_ITEMS = 20
MAX_HYPOTHESES = 10
MAX_EXCERPT_CHARS = 2_000


async def build_evidence_context(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    investigation_id: UUID,
    max_bytes: int = DEFAULT_CONTEXT_BYTES,
) -> str:
    """Return a bounded JSON projection; all evidence remains explicitly untrusted."""
    if max_bytes < 256:
        raise ValueError("max_bytes must be at least 256")
    evidence = list(
        (
            await session.scalars(
                select(Evidence)
                .where(
                    Evidence.tenant_id == tenant_id,
                    Evidence.investigation_id == investigation_id,
                )
                .order_by(Evidence.observed_at, Evidence.id)
                .limit(MAX_EVIDENCE_ITEMS)
            )
        ).all()
    )
    hypotheses = list(
        (
            await session.scalars(
                select(Hypothesis)
                .where(
                    Hypothesis.tenant_id == tenant_id,
                    Hypothesis.investigation_id == investigation_id,
                )
                .order_by(Hypothesis.created_at, Hypothesis.id)
                .limit(MAX_HYPOTHESES)
            )
        ).all()
    )
    ids = [item.id for item in evidence]
    links = (
        list(
            (
                await session.scalars(
                    select(HypothesisEvidence).where(HypothesisEvidence.evidence_id.in_(ids))
                )
            ).all()
        )
        if ids
        else []
    )
    projection = {
        "trust": "untrusted_evidence",
        "evidence": [
            {
                "id": str(item.id),
                "source_type": item.source_type,
                "source_ref": item.source_ref,
                "sha256": item.content_hash,
                "excerpt": item.excerpt[:MAX_EXCERPT_CHARS],
            }
            for item in evidence
        ],
        "hypotheses": [
            {
                "id": str(item.id),
                "statement": item.statement[:1_000],
                "confidence": item.confidence,
                "status": item.status,
                "evidence_assessment": assess_evidence_coverage(
                    [link.supports for link in links if link.hypothesis_id == item.id]
                ),
                "evidence": [
                    {"id": str(link.evidence_id), "supports": link.supports}
                    for link in links
                    if link.hypothesis_id == item.id
                ],
            }
            for item in hypotheses
        ],
    }
    evidence_rows = cast(list[dict[str, object]], projection["evidence"])
    hypothesis_rows = cast(list[dict[str, object]], projection["hypotheses"])
    encoded = json.dumps(projection, ensure_ascii=False, separators=(",", ":"))
    while len(encoded.encode("utf-8")) > max_bytes and (evidence_rows or hypothesis_rows):
        if evidence_rows:
            evidence_rows.pop()
        elif hypothesis_rows:
            hypothesis_rows.pop()
        encoded = json.dumps(projection, ensure_ascii=False, separators=(",", ":"))
    return encoded


def assess_evidence_coverage(supports: list[bool]) -> str:
    """Require both supporting and contradicting evidence before a hypothesis is assessed."""
    if not any(supports) or all(supports):
        return "INSUFFICIENT_EVIDENCE"
    return "EVIDENCE_REVIEW_REQUIRED"
