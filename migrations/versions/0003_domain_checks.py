"""Constrain persisted roles and incident workflow values."""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_domain_checks"
down_revision: str | None = "0002_incident_domain"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add database checks so direct writes cannot bypass domain enums."""
    with op.batch_alter_table("users") as batch:
        batch.create_check_constraint(
            "ck_users_role",
            "role IN ('VIEWER', 'ENGINEER', 'SRE', 'INCIDENT_COMMANDER', 'APPROVER', 'ADMIN')",
        )
    with op.batch_alter_table("incidents") as batch:
        batch.create_check_constraint(
            "ck_incidents_severity",
            "severity IN ('SEV1', 'SEV2', 'SEV3', 'SEV4', 'SEV5', 'CRITICAL', 'HIGH', "
            "'MEDIUM', 'LOW')",
        )
        batch.create_check_constraint(
            "ck_incidents_status",
            "status IN ('OPEN', 'TRIAGING', 'INVESTIGATING', 'ROOT_CAUSE_IDENTIFIED', "
            "'REMEDIATION_PROPOSED', 'VERIFICATION', 'PR_OPEN', 'AWAITING_REVIEW', "
            "'APPROVED', 'DEPLOYING', 'RESOLVED', 'FAILED', 'CANCELLED')",
        )


def downgrade() -> None:
    """Remove the workflow checks."""
    with op.batch_alter_table("incidents") as batch:
        batch.drop_constraint("ck_incidents_status", type_="check")
        batch.drop_constraint("ck_incidents_severity", type_="check")
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("ck_users_role", type_="check")
