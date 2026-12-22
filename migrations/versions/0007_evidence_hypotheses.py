"""Persist immutable investigation evidence, hypotheses, and provenance links."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_evidence_hypotheses"
down_revision: str | None = "0006_codex_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create tenant-scoped evidence and hypothesis records."""
    uuid = sa.Uuid(as_uuid=True)
    op.create_table(
        "evidence",
        sa.Column("id", uuid, primary_key=True, nullable=False),
        sa.Column(
            "tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "investigation_id",
            uuid,
            sa.ForeignKey("investigations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_ref", sa.String(512), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(content_hash) = 64", name="ck_evidence_sha256_length"),
        sa.UniqueConstraint(
            "tenant_id",
            "investigation_id",
            "source_type",
            "source_ref",
            "content_hash",
            name="uq_evidence_source_hash",
        ),
    )
    op.create_index(
        "ix_evidence_investigation_observed",
        "evidence",
        ["tenant_id", "investigation_id", "observed_at"],
    )
    op.create_table(
        "hypotheses",
        sa.Column("id", uuid, primary_key=True, nullable=False),
        sa.Column(
            "tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "investigation_id",
            uuid,
            sa.ForeignKey("investigations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="SUSPECTED"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_hypotheses_confidence"),
    )
    op.create_index("ix_hypotheses_investigation", "hypotheses", ["tenant_id", "investigation_id"])
    op.create_table(
        "hypothesis_evidence",
        sa.Column(
            "hypothesis_id",
            uuid,
            sa.ForeignKey("hypotheses.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "evidence_id",
            uuid,
            sa.ForeignKey("evidence.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("supports", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("hypothesis_id", "evidence_id", name="uq_hypothesis_evidence"),
    )


def downgrade() -> None:
    """Drop provenance links before their parent records."""
    op.drop_table("hypothesis_evidence")
    op.drop_index("ix_hypotheses_investigation", table_name="hypotheses")
    op.drop_table("hypotheses")
    op.drop_index("ix_evidence_investigation_observed", table_name="evidence")
    op.drop_table("evidence")
