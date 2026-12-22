"""Add durable investigation records to the incident domain."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_investigations"
down_revision: str | None = "0003_domain_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create tenant-scoped investigation records."""
    uuid_type = sa.Uuid(as_uuid=True)
    op.create_table(
        "investigations",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "incident_id",
            uuid_type,
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("codex_thread_id", sa.String(255)),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("summary", sa.Text()),
        sa.Column("confidence", sa.Float()),
        sa.Column("created_by", uuid_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_investigations_confidence",
        ),
    )
    op.create_index("ix_investigation_tenant_status", "investigations", ["tenant_id", "status"])
    op.create_index(
        "ix_investigation_tenant_incident", "investigations", ["tenant_id", "incident_id"]
    )


def downgrade() -> None:
    """Drop investigation records and indexes."""
    op.drop_index("ix_investigation_tenant_incident", table_name="investigations")
    op.drop_index("ix_investigation_tenant_status", table_name="investigations")
    op.drop_table("investigations")
