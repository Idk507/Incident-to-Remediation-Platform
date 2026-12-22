"""Establish the initial empty foundation revision."""

from collections.abc import Sequence

revision: str = "0001_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Reserve the initial schema revision."""


def downgrade() -> None:
    """Remove the initial schema revision marker."""
