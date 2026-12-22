"""Deterministic incident status transition rules."""

from enum import StrEnum

from itr_api.errors import ApiError


class IncidentStatus(StrEnum):
    """Persisted incident workflow states."""

    OPEN = "OPEN"
    TRIAGING = "TRIAGING"
    INVESTIGATING = "INVESTIGATING"
    ROOT_CAUSE_IDENTIFIED = "ROOT_CAUSE_IDENTIFIED"
    REMEDIATION_PROPOSED = "REMEDIATION_PROPOSED"
    VERIFICATION = "VERIFICATION"
    PR_OPEN = "PR_OPEN"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    APPROVED = "APPROVED"
    DEPLOYING = "DEPLOYING"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ALLOWED_TRANSITIONS: dict[IncidentStatus, frozenset[IncidentStatus]] = {
    IncidentStatus.OPEN: frozenset(
        {IncidentStatus.TRIAGING, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
    ),
    IncidentStatus.TRIAGING: frozenset(
        {IncidentStatus.INVESTIGATING, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
    ),
    IncidentStatus.INVESTIGATING: frozenset(
        {IncidentStatus.ROOT_CAUSE_IDENTIFIED, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
    ),
    IncidentStatus.ROOT_CAUSE_IDENTIFIED: frozenset(
        {IncidentStatus.REMEDIATION_PROPOSED, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
    ),
    IncidentStatus.REMEDIATION_PROPOSED: frozenset(
        {IncidentStatus.VERIFICATION, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
    ),
    IncidentStatus.VERIFICATION: frozenset(
        {
            IncidentStatus.REMEDIATION_PROPOSED,
            IncidentStatus.PR_OPEN,
            IncidentStatus.FAILED,
            IncidentStatus.CANCELLED,
        }
    ),
    IncidentStatus.PR_OPEN: frozenset({IncidentStatus.AWAITING_REVIEW, IncidentStatus.FAILED}),
    IncidentStatus.AWAITING_REVIEW: frozenset(
        {IncidentStatus.APPROVED, IncidentStatus.REMEDIATION_PROPOSED, IncidentStatus.FAILED}
    ),
    IncidentStatus.APPROVED: frozenset({IncidentStatus.DEPLOYING, IncidentStatus.CANCELLED}),
    IncidentStatus.DEPLOYING: frozenset({IncidentStatus.RESOLVED, IncidentStatus.FAILED}),
    IncidentStatus.RESOLVED: frozenset(),
    IncidentStatus.FAILED: frozenset(),
    IncidentStatus.CANCELLED: frozenset(),
}


def validate_transition(current: IncidentStatus, target: IncidentStatus) -> None:
    """Raise a stable API error if an incident transition is not allowed."""
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ApiError(
            code="INVALID_INCIDENT_TRANSITION",
            message=f"Incident cannot transition from {current.value} to {target.value}.",
            status_code=409,
        )
