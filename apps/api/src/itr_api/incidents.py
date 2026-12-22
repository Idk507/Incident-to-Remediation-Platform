"""Tenant-scoped incident APIs and transactional state transitions."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from itr_api.auth import Principal, get_principal, require_roles
from itr_api.database import get_session
from itr_api.domain import IncidentStatus, validate_transition
from itr_api.errors import ApiError
from itr_api.models import AuditEvent, Incident, IncidentTransition, OutboxEvent, Service
from itr_api.schemas import (
    IncidentCreate,
    IncidentListResponse,
    IncidentResponse,
    IncidentTransitionRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])


def request_hash(payload: IncidentCreate) -> str:
    """Hash canonical request data to detect idempotency-key misuse."""
    encoded = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def tenant_incident_query(tenant_id: UUID) -> Select[Incident]:
    """Return the base query constrained to one tenant."""
    return select(Incident).where(Incident.tenant_id == tenant_id)


def record_audit(
    session: AsyncSession,
    *,
    principal: Principal,
    action: str,
    resource_id: UUID,
    correlation_id: str,
    details: dict[str, object],
) -> None:
    """Add a tenant-scoped audit event to the current transaction."""
    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action=action,
            resource_type="incident",
            resource_id=resource_id,
            correlation_id=correlation_id,
            details=details,
        )
    )


def record_outbox(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    aggregate_id: UUID,
    event_type: str,
    payload: dict[str, object],
) -> None:
    """Add a domain event to the same transaction as its source change."""
    session.add(
        OutboxEvent(
            tenant_id=tenant_id,
            aggregate_type="incident",
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=payload,
        )
    )


@router.post("", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
async def create_incident(
    payload: IncidentCreate,
    response: Response,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=255),
    principal: Principal = Depends(get_principal),
    _: None = Depends(require_roles("ENGINEER", "SRE", "INCIDENT_COMMANDER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> Incident:
    """Create one incident, safely replaying duplicate request or source IDs."""
    payload_hash = request_hash(payload)
    if payload.service_id is not None:
        service_exists = await session.scalar(
            select(Service.id).where(
                Service.id == payload.service_id,
                Service.tenant_id == principal.tenant_id,
            )
        )
        if service_exists is None:
            raise ApiError(
                code="SERVICE_NOT_FOUND",
                message="The service does not exist in the authenticated tenant.",
                status_code=404,
            )
    by_request = (
        await session.scalars(
            tenant_incident_query(principal.tenant_id).where(
                Incident.idempotency_key == idempotency_key
            )
        )
    ).first()
    if by_request:
        if by_request.request_hash != payload_hash:
            record_audit(
                session,
                principal=principal,
                action="INCIDENT_INGESTION_REJECTED",
                resource_id=by_request.id,
                correlation_id=request.state.correlation_id,
                details={"reason": "idempotency_key_reused"},
            )
            await session.commit()
            raise ApiError(
                code="IDEMPOTENCY_KEY_REUSED",
                message="The idempotency key was already used for a different request.",
                status_code=409,
            )
        record_audit(
            session,
            principal=principal,
            action="INCIDENT_INGESTION_DEDUPED",
            resource_id=by_request.id,
            correlation_id=request.state.correlation_id,
            details={"reason": "idempotency_key_replay"},
        )
        await session.commit()
        response.status_code = status.HTTP_200_OK
        return by_request

    by_source = (
        await session.scalars(
            tenant_incident_query(principal.tenant_id).where(
                Incident.source == payload.source,
                Incident.external_id == payload.external_id,
            )
        )
    ).first()
    if by_source:
        record_audit(
            session,
            principal=principal,
            action="INCIDENT_INGESTION_DEDUPED",
            resource_id=by_source.id,
            correlation_id=request.state.correlation_id,
            details={"reason": "external_incident_duplicate"},
        )
        await session.commit()
        response.status_code = status.HTTP_200_OK
        return by_source

    incident = Incident(
        tenant_id=principal.tenant_id,
        source=payload.source,
        external_id=payload.external_id,
        idempotency_key=idempotency_key,
        request_hash=payload_hash,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        service_id=payload.service_id,
        environment=payload.environment,
        detected_at=payload.detected_at,
        metadata_json=payload.metadata,
    )
    session.add(incident)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        duplicate = (
            await session.scalars(
                tenant_incident_query(principal.tenant_id).where(
                    (Incident.idempotency_key == idempotency_key)
                    | (
                        (Incident.source == payload.source)
                        & (Incident.external_id == payload.external_id)
                    )
                )
            )
        ).first()
        if duplicate:
            is_key_reuse = (
                duplicate.idempotency_key == idempotency_key
                and duplicate.request_hash != payload_hash
            )
            record_audit(
                session,
                principal=principal,
                action=(
                    "INCIDENT_INGESTION_REJECTED" if is_key_reuse else "INCIDENT_INGESTION_DEDUPED"
                ),
                resource_id=duplicate.id,
                correlation_id=request.state.correlation_id,
                details={
                    "reason": "idempotency_key_reused" if is_key_reuse else "concurrent_duplicate"
                },
            )
            await session.commit()
            response.status_code = status.HTTP_200_OK
            if is_key_reuse:
                raise ApiError(
                    code="IDEMPOTENCY_KEY_REUSED",
                    message="The idempotency key was already used for a different request.",
                    status_code=409,
                ) from error
            return duplicate
        raise ApiError(
            code="INCIDENT_CONFLICT",
            message="The incident could not be created because of a conflicting request.",
            status_code=409,
        ) from error

    correlation_id = request.state.correlation_id
    record_audit(
        session,
        principal=principal,
        action="INCIDENT_CREATED",
        resource_id=incident.id,
        correlation_id=correlation_id,
        details={"source": payload.source, "severity": payload.severity},
    )
    record_outbox(
        session,
        tenant_id=principal.tenant_id,
        aggregate_id=incident.id,
        event_type="IncidentCreated",
        payload={"incident_id": str(incident.id), "status": incident.status},
    )
    await session.commit()
    logger.info(
        "incident.created",
        extra={"incident_id": str(incident.id), "tenant_id": str(principal.tenant_id)},
    )
    return incident


@router.get("", response_model=IncidentListResponse)
async def list_incidents(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    incident_status: IncidentStatus | None = Query(default=None, alias="status"),
) -> IncidentListResponse:
    """List incidents for the authenticated tenant with bounded pagination."""
    query = tenant_incident_query(principal.tenant_id)
    count_query = (
        select(func.count()).select_from(Incident).where(Incident.tenant_id == principal.tenant_id)
    )
    if incident_status:
        query = query.where(Incident.status == incident_status.value)
        count_query = count_query.where(Incident.status == incident_status.value)
    items = list(
        (
            await session.scalars(
                query.order_by(Incident.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
    )
    total = int(await session.scalar(count_query) or 0)
    return IncidentListResponse(items=items, limit=limit, offset=offset, total=total)


@router.get("/{incident_id}", response_model=IncidentResponse)
async def get_incident(
    incident_id: UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> Incident:
    """Return one incident only when it belongs to the authenticated tenant."""
    incident = (
        await session.scalars(
            tenant_incident_query(principal.tenant_id).where(Incident.id == incident_id)
        )
    ).first()
    if incident is None:
        raise ApiError(code="INCIDENT_NOT_FOUND", message="Incident not found.", status_code=404)
    return incident


@router.post("/{incident_id}/transitions", response_model=IncidentResponse)
async def transition_incident(
    incident_id: UUID,
    payload: IncidentTransitionRequest,
    request: Request,
    principal: Principal = Depends(get_principal),
    _: None = Depends(require_roles("ENGINEER", "SRE", "INCIDENT_COMMANDER", "APPROVER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> Incident:
    """Apply an allowed status transition and persist its audit record atomically."""
    incident = (
        await session.scalars(
            tenant_incident_query(principal.tenant_id)
            .where(Incident.id == incident_id)
            .with_for_update()
        )
    ).first()
    if incident is None:
        raise ApiError(code="INCIDENT_NOT_FOUND", message="Incident not found.", status_code=404)
    current = IncidentStatus(incident.status)
    correlation_id = request.state.correlation_id
    allowed_roles = {
        IncidentStatus.APPROVED: {"APPROVER", "ADMIN"},
        IncidentStatus.DEPLOYING: {"SRE", "INCIDENT_COMMANDER", "ADMIN"},
    }.get(payload.new_status)
    if allowed_roles is None and principal.role == "APPROVER":
        allowed_roles = set()
    if allowed_roles is not None and principal.role not in allowed_roles:
        record_audit(
            session,
            principal=principal,
            action="AUTHORIZATION_DENIED",
            resource_id=incident.id,
            correlation_id=correlation_id,
            details={"target_status": payload.new_status.value, "role": principal.role},
        )
        await session.commit()
        raise ApiError(
            code="INSUFFICIENT_ROLE",
            message="The account does not have permission for this status transition.",
            status_code=403,
        )
    try:
        validate_transition(current, payload.new_status)
    except ApiError:
        record_audit(
            session,
            principal=principal,
            action="INCIDENT_TRANSITION_REJECTED",
            resource_id=incident.id,
            correlation_id=correlation_id,
            details={"from": current.value, "to": payload.new_status.value},
        )
        await session.commit()
        raise
    incident.status = payload.new_status.value
    incident.updated_at = datetime.now(UTC)
    if payload.new_status == IncidentStatus.RESOLVED:
        incident.resolved_at = incident.updated_at
    session.add(
        IncidentTransition(
            tenant_id=principal.tenant_id,
            incident_id=incident.id,
            actor_id=principal.actor_id,
            previous_state=current.value,
            new_state=payload.new_status.value,
            reason=payload.reason,
            correlation_id=correlation_id,
        )
    )
    record_audit(
        session,
        principal=principal,
        action="INCIDENT_STATUS_CHANGED",
        resource_id=incident.id,
        correlation_id=correlation_id,
        details={"from": current.value, "to": payload.new_status.value},
    )
    record_outbox(
        session,
        tenant_id=principal.tenant_id,
        aggregate_id=incident.id,
        event_type="IncidentStatusChanged",
        payload={
            "incident_id": str(incident.id),
            "previous_status": current.value,
            "new_status": payload.new_status.value,
        },
    )
    await session.commit()
    return incident
