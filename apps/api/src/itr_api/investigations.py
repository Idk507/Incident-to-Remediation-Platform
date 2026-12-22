"""Tenant-scoped Codex investigation lifecycle API with durable event replay."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from itr_api.auth import Principal, get_principal, require_roles
from itr_api.database import get_session
from itr_api.errors import ApiError
from itr_api.models import AuditEvent, Incident, Investigation, InvestigationEvent, OutboxEvent

logger = logging.getLogger(__name__)
start_router = APIRouter(prefix="/api/v1/incidents", tags=["investigations"])
router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])
INVESTIGATOR_ROLES = ("ENGINEER", "SRE", "INCIDENT_COMMANDER", "ADMIN")
TERMINAL_STATUSES = {"COMPLETED", "FAILED", "CANCELLED"}


class InvestigationRequest(BaseModel):
    """Bounded objective for a read-only Codex investigation."""

    objective: str = Field(min_length=8, max_length=2_000)


class InvestigationResponse(BaseModel):
    """Persisted platform state, Codex identifiers, and user-facing summary."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    status: str
    codex_thread_id: str | None
    codex_turn_id: str | None
    codex_runtime_version: str | None
    summary: str | None
    created_at: datetime
    completed_at: datetime | None


class InvestigationEventResponse(BaseModel):
    """Allowlisted public Codex event suitable for SSE replay."""

    model_config = ConfigDict(from_attributes=True)

    sequence: int
    event_type: str
    payload: dict[str, object]
    created_at: datetime


async def _workspace_ready(request: Request) -> None:
    """Fail closed when the runtime has no explicit isolated workspace."""
    try:
        await request.app.state.codex_manager.ensure_ready()
    except RuntimeError as error:
        raise ApiError(
            code="CODEX_WORKSPACE_NOT_CONFIGURED",
            message="The Codex sandbox runtime is not ready.",
            status_code=503,
        ) from error


def _incident_context(incident: Incident) -> str:
    """Create bounded, explicitly untrusted evidence for the agent prompt."""
    return json.dumps(
        {
            "id": str(incident.id),
            "title": incident.title,
            "description": incident.description[:10_000],
            "severity": incident.severity,
            "status": incident.status,
            "environment": incident.environment,
            "source": incident.source,
            "metadata": incident.metadata_json,
        },
        ensure_ascii=False,
        default=str,
    )[:16_384]


def _audit(
    session: AsyncSession,
    *,
    principal: Principal,
    action: str,
    investigation_id: UUID,
    correlation_id: str,
    details: dict[str, object],
) -> None:
    """Add a tenant-scoped audit record to the current database transaction."""
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action=action,
            resource_type="investigation",
            resource_id=investigation_id,
            correlation_id=correlation_id,
            details=details,
        )
    )


@start_router.post(
    "/{incident_id}/investigations",
    response_model=InvestigationResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_investigation(
    incident_id: UUID,
    payload: InvestigationRequest,
    request: Request,
    principal: Principal = Depends(get_principal),
    _: None = Depends(require_roles(*INVESTIGATOR_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Investigation:
    """Persist an investigation then start its Codex thread and streamed turn."""
    await _workspace_ready(request)
    incident = await session.scalar(
        select(Incident).where(
            Incident.id == incident_id, Incident.tenant_id == principal.tenant_id
        )
    )
    if incident is None:
        raise ApiError(code="INCIDENT_NOT_FOUND", message="Incident not found.", status_code=404)

    investigation = Investigation(
        id=uuid4(),
        tenant_id=principal.tenant_id,
        incident_id=incident.id,
        status="STARTING",
        objective=payload.objective,
        created_by=principal.actor_id,
    )
    session.add(investigation)
    _audit(
        session,
        principal=principal,
        action="INVESTIGATION_STARTED",
        investigation_id=investigation.id,
        correlation_id=request.state.correlation_id,
        details={"incident_id": str(incident.id), "runtime": "codex-app-server"},
    )
    session.add(
        OutboxEvent(
            tenant_id=principal.tenant_id,
            aggregate_type="investigation",
            aggregate_id=investigation.id,
            event_type="investigation.started",
            payload={"incident_id": str(incident.id)},
        )
    )
    await session.commit()

    manager = request.app.state.codex_manager
    try:
        await manager.start(
            investigation_id=investigation.id,
            tenant_id=principal.tenant_id,
            objective=payload.objective,
            incident_context=_incident_context(incident),
        )
    except Exception as error:
        logger.exception(
            "codex.thread_start_failed", extra={"investigation_id": str(investigation.id)}
        )
        investigation.status = "FAILED"
        investigation.completed_at = datetime.now(UTC)
        _audit(
            session,
            principal=principal,
            action="INVESTIGATION_FAILED_TO_START",
            investigation_id=investigation.id,
            correlation_id=request.state.correlation_id,
            details={"error_type": type(error).__name__},
        )
        await session.commit()
        raise ApiError(
            code="CODEX_THREAD_START_FAILED",
            message="Codex could not start this investigation.",
            status_code=503,
        ) from error
    await session.refresh(investigation)
    return investigation


async def _tenant_investigation(
    session: AsyncSession, investigation_id: UUID, tenant_id: UUID
) -> Investigation:
    """Load one investigation only within the authenticated tenant."""
    investigation = await session.scalar(
        select(Investigation).where(
            Investigation.id == investigation_id,
            Investigation.tenant_id == tenant_id,
        )
    )
    if investigation is None:
        raise ApiError(
            code="INVESTIGATION_NOT_FOUND",
            message="Investigation not found.",
            status_code=404,
        )
    return investigation


@router.get("/{investigation_id}", response_model=InvestigationResponse)
async def get_investigation(
    investigation_id: UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> Investigation:
    """Return durable investigation state after tenant authorization."""
    return await _tenant_investigation(session, investigation_id, principal.tenant_id)


@router.post("/{investigation_id}/resume", response_model=InvestigationResponse, status_code=202)
async def resume_investigation(
    investigation_id: UUID,
    request: Request,
    payload: InvestigationRequest | None = None,
    principal: Principal = Depends(get_principal),
    _: None = Depends(require_roles(*INVESTIGATOR_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Investigation:
    """Resume a persisted Codex thread with another bounded investigation turn."""
    await _workspace_ready(request)
    investigation = await _tenant_investigation(session, investigation_id, principal.tenant_id)
    if not investigation.codex_thread_id:
        raise ApiError(
            code="CODEX_THREAD_NOT_RESUMABLE",
            message="This investigation has no persisted Codex thread.",
            status_code=409,
        )
    incident = await session.scalar(
        select(Incident).where(
            Incident.id == investigation.incident_id,
            Incident.tenant_id == principal.tenant_id,
        )
    )
    if incident is None:
        raise ApiError(code="INCIDENT_NOT_FOUND", message="Incident not found.", status_code=404)
    objective = payload.objective if payload else investigation.objective
    try:
        await request.app.state.codex_manager.start(
            investigation_id=investigation.id,
            tenant_id=principal.tenant_id,
            objective=objective,
            incident_context=_incident_context(incident),
            resume_thread_id=investigation.codex_thread_id,
        )
    except RuntimeError as error:
        raise ApiError(
            code="CODEX_THREAD_BUSY",
            message="This investigation cannot be resumed while its current turn is active.",
            status_code=409,
        ) from error
    await session.refresh(investigation)
    return investigation


@router.post("/{investigation_id}/interrupt", status_code=202)
async def interrupt_investigation(
    investigation_id: UUID,
    request: Request,
    principal: Principal = Depends(get_principal),
    _: None = Depends(require_roles(*INVESTIGATOR_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Interrupt the current turn through the app-server lifecycle API."""
    await _tenant_investigation(session, investigation_id, principal.tenant_id)
    stopped = await request.app.state.codex_manager.interrupt(investigation_id, principal.tenant_id)
    if not stopped:
        raise ApiError(
            code="CODEX_TURN_NOT_ACTIVE",
            message="There is no active Codex turn to interrupt.",
            status_code=409,
        )
    return {"status": "interrupt_requested"}


@router.get("/{investigation_id}/events")
async def stream_investigation_events(
    investigation_id: UUID,
    request: Request,
    after: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """Stream and replay allowlisted durable app-server events using SSE."""
    await _tenant_investigation(session, investigation_id, principal.tenant_id)

    async def events() -> AsyncIterator[str]:
        sequence = after
        while True:
            rows = list(
                (
                    await session.scalars(
                        select(InvestigationEvent)
                        .where(
                            InvestigationEvent.tenant_id == principal.tenant_id,
                            InvestigationEvent.investigation_id == investigation_id,
                            InvestigationEvent.sequence > sequence,
                        )
                        .order_by(InvestigationEvent.sequence)
                        .limit(100)
                    )
                ).all()
            )
            for event in rows:
                sequence = event.sequence
                body = InvestigationEventResponse.model_validate(event).model_dump_json()
                yield f"id: {sequence}\nevent: {event.event_type}\ndata: {body}\n\n"
            current_status = await session.scalar(
                select(Investigation.status).where(
                    Investigation.id == investigation_id,
                    Investigation.tenant_id == principal.tenant_id,
                )
            )
            if current_status in TERMINAL_STATUSES and not rows:
                break
            if await request.is_disconnected():
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(events(), media_type="text/event-stream")
