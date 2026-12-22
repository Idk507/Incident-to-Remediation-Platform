"""Validated API request and response contracts."""

import json
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from itr_api.domain import IncidentStatus


class IncidentCreate(BaseModel):
    """External or user-submitted incident payload."""

    source: str = Field(min_length=1, max_length=80)
    external_id: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=20_000)
    severity: str = Field(pattern=r"^(SEV[1-5]|CRITICAL|HIGH|MEDIUM|LOW)$")
    service_id: UUID | None = None
    environment: str = Field(min_length=1, max_length=100)
    detected_at: datetime
    metadata: dict[str, object] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def bound_metadata(cls, value: dict[str, object]) -> dict[str, object]:
        """Reject oversized metadata before it reaches persistence or agent context."""
        if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > 16_384:
            raise ValueError("metadata must be at most 16 KiB")
        return value


class IncidentTransitionRequest(BaseModel):
    """Requested deterministic incident state transition."""

    new_status: IncidentStatus
    reason: str = Field(min_length=1, max_length=2_000)


class IncidentResponse(BaseModel):
    """Public incident representation without internal idempotency data."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID
    source: str
    external_id: str
    title: str
    description: str
    severity: str
    status: IncidentStatus
    service_id: UUID | None
    environment: str
    detected_at: datetime
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    metadata: dict[str, object] = Field(validation_alias="metadata_json")


class IncidentListResponse(BaseModel):
    """Paginated incident list."""

    items: list[IncidentResponse]
    limit: int
    offset: int
    total: int
