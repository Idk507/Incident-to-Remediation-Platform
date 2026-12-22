"""Persist Codex thread/turn metadata and replayable lifecycle events."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_codex_lifecycle"
down_revision: str | None = "0005_transactional_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add resumable Codex metadata and tenant-scoped event replay storage."""
    uuid_type = sa.Uuid(as_uuid=True)
    op.add_column("investigations", sa.Column("codex_turn_id", sa.String(255)))
    op.add_column("investigations", sa.Column("codex_runtime_version", sa.String(80)))
    op.create_index(
        "ix_investigation_tenant_thread", "investigations", ["tenant_id", "codex_thread_id"]
    )
    op.create_table(
        "investigation_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "investigation_id",
            uuid_type,
            sa.ForeignKey("investigations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(120), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "investigation_id", "sequence", name="uq_investigation_event_sequence"
        ),
    )
    op.create_index(
        "ix_investigation_events_replay",
        "investigation_events",
        ["tenant_id", "investigation_id", "sequence"],
    )


def downgrade() -> None:
    """Remove Codex lifecycle event storage."""
    op.drop_index("ix_investigation_events_replay", table_name="investigation_events")
    op.drop_table("investigation_events")
    op.drop_index("ix_investigation_tenant_thread", table_name="investigations")
    op.drop_column("investigations", "codex_runtime_version")
    op.drop_column("investigations", "codex_turn_id")
