"""Create tenant, incident, and audit tables for the Phase 1 domain."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_incident_domain"
down_revision: str | None = "0001_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create tenant-scoped domain tables and query indexes."""
    uuid_type = sa.Uuid(as_uuid=True)
    json_value = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "tenants",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "users",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("external_subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("role", sa.String(40), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "external_subject", name="uq_users_tenant_subject"),
    )
    op.create_table(
        "services",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "name", name="uq_services_tenant_name"),
    )
    op.create_table(
        "repositories",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("owner", sa.String(200), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("external_id", sa.String(255)),
        sa.UniqueConstraint(
            "tenant_id", "provider", "owner", "name", name="uq_repositories_tenant_origin"
        ),
    )
    op.create_table(
        "incidents",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(30), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("service_id", uuid_type, sa.ForeignKey("services.id", ondelete="SET NULL")),
        sa.Column("environment", sa.String(100), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("metadata", json_value, nullable=False),
        sa.UniqueConstraint("tenant_id", "source", "external_id", name="uq_incident_external"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_incident_idempotency"),
    )
    op.create_index("ix_incident_tenant_created", "incidents", ["tenant_id", "created_at"])
    op.create_index("ix_incident_tenant_status", "incidents", ["tenant_id", "status"])
    op.create_table(
        "incident_transitions",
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
        sa.Column("actor_id", uuid_type, nullable=False),
        sa.Column("previous_state", sa.String(40), nullable=False),
        sa.Column("new_state", sa.String(40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_transition_tenant_incident", "incident_transitions", ["tenant_id", "incident_id"]
    )
    op.create_table(
        "audit_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("actor_id", uuid_type, nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(100), nullable=False),
        sa.Column("resource_id", uuid_type, nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("details", json_value, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_audit_tenant_created", "audit_events", ["tenant_id", "created_at"])


def downgrade() -> None:
    """Drop the tables created by this revision in dependency order."""
    op.drop_index("ix_audit_tenant_created", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_transition_tenant_incident", table_name="incident_transitions")
    op.drop_table("incident_transitions")
    op.drop_index("ix_incident_tenant_status", table_name="incidents")
    op.drop_index("ix_incident_tenant_created", table_name="incidents")
    op.drop_table("incidents")
    op.drop_table("repositories")
    op.drop_table("services")
    op.drop_table("users")
    op.drop_table("tenants")
