"""Locally testable, signed GitHub Actions failure webhook adapter."""

import hashlib
import hmac
import os
from datetime import UTC, datetime
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from itr_api.database import get_session
from itr_api.errors import ApiError
from itr_api.models import AuditEvent, Incident, OutboxEvent, Repository

router = APIRouter(prefix="/api/v1/webhooks/github", tags=["github-webhooks"])
MAX_BODY_BYTES = 1_048_576


class WorkflowRun(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int
    name: str = Field(default="GitHub Actions", max_length=255)
    conclusion: str
    html_url: str = Field(default="", max_length=2_048)
    head_sha: str = Field(default="", max_length=64)
    head_branch: str = Field(default="", max_length=255)
    run_number: int | None = None


class RepositoryPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    full_name: str = Field(max_length=255)
    html_url: str = Field(default="", max_length=2_048)


class WorkflowEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action: str = Field(max_length=80)
    workflow_run: WorkflowRun
    repository: RepositoryPayload


def verify_signature(secret: str, body: bytes, signature: str | None) -> bool:
    """Compare GitHub's SHA-256 signature against the exact raw request bytes."""
    if not signature or not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/workflow_run")
async def github_workflow_run(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> JSONResponse:
    """Create one tenant-scoped incident from a signed failed workflow event."""
    secret = os.environ.get("ITR_GITHUB_WEBHOOK_SECRET", "")
    if not secret:
        raise ApiError(
            code="GITHUB_WEBHOOK_NOT_CONFIGURED",
            message="Webhook secret is not configured.",
            status_code=503,
        )
    if x_github_event != "workflow_run":
        raise ApiError(
            code="GITHUB_EVENT_UNSUPPORTED", message="Only workflow_run events are accepted."
        )
    if not x_github_delivery or len(x_github_delivery) > 255:
        raise ApiError(code="GITHUB_DELIVERY_INVALID", message="A bounded delivery ID is required.")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BODY_BYTES:
        raise ApiError(
            code="GITHUB_PAYLOAD_TOO_LARGE",
            message="Webhook payload exceeds 1 MiB.",
            status_code=413,
        )
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunk) > MAX_BODY_BYTES - len(chunks):
            raise ApiError(
                code="GITHUB_PAYLOAD_TOO_LARGE",
                message="Webhook payload exceeds 1 MiB.",
                status_code=413,
            )
        chunks.extend(chunk)
    body = bytes(chunks)
    if not verify_signature(secret, body, x_hub_signature_256):
        raise ApiError(
            code="GITHUB_SIGNATURE_INVALID",
            message="Webhook signature is invalid.",
            status_code=401,
        )
    try:
        event = WorkflowEvent.model_validate_json(body)
    except ValidationError as error:
        raise ApiError(
            code="GITHUB_PAYLOAD_INVALID", message="Workflow payload is invalid.", status_code=422
        ) from error
    if event.action != "completed" or event.workflow_run.conclusion != "failure":
        return JSONResponse({"status": "ignored"}, status_code=202)

    repositories = list(
        (
            await session.scalars(
                select(Repository).where(
                    Repository.provider == "github",
                    Repository.external_id == str(event.repository.id),
                )
            )
        ).all()
    )
    if len(repositories) != 1:
        raise ApiError(
            code="GITHUB_REPOSITORY_SCOPE_INVALID",
            message="The signed repository is not mapped to exactly one tenant.",
            status_code=403 if not repositories else 409,
        )
    tenant_id: UUID = repositories[0].tenant_id

    # Delivery is a header and is not covered by GitHub's body signature; key on signed IDs.
    external_id = f"{event.repository.id}:{event.workflow_run.id}"
    existing = await session.scalar(
        select(Incident).where(
            Incident.tenant_id == tenant_id,
            Incident.source == "github_actions",
            Incident.external_id == external_id,
        )
    )
    if existing is not None:
        return JSONResponse(
            {"status": "duplicate", "incident_id": str(existing.id)}, status_code=200
        )
    incident = Incident(
        id=uuid5(tenant_id, external_id),
        tenant_id=tenant_id,
        source="github_actions",
        external_id=external_id,
        title=f"GitHub Actions failed: {event.workflow_run.name}"[:500],
        description=(
            f"Workflow {event.workflow_run.name!r} failed in {event.repository.full_name}. "
            f"Run: {event.workflow_run.html_url} Commit: {event.workflow_run.head_sha}"
        )[:10_000],
        severity="HIGH",
        environment="ci",
        detected_at=datetime.now(UTC),
        metadata_json={
            "repository": event.repository.full_name,
            "repository_url": event.repository.html_url,
            "run_id": event.workflow_run.id,
            "run_number": event.workflow_run.run_number,
            "run_url": event.workflow_run.html_url,
            "head_sha": event.workflow_run.head_sha,
            "head_branch": event.workflow_run.head_branch,
            "delivery_id": x_github_delivery,
        },
        idempotency_key=f"github:{external_id}"[:255],
        request_hash=hashlib.sha256(body).hexdigest(),
    )
    session.add(incident)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_id=uuid5(tenant_id, "github-webhook"),
            action="GITHUB_WORKFLOW_FAILURE_INGESTED",
            resource_type="incident",
            resource_id=incident.id,
            correlation_id=f"github:{x_github_delivery}"[:64],
            details={"repository_id": event.repository.id, "run_id": event.workflow_run.id},
        )
    )
    session.add(
        OutboxEvent(
            tenant_id=tenant_id,
            aggregate_type="incident",
            aggregate_id=incident.id,
            event_type="incident.github_workflow_failed",
            payload={"delivery_id": x_github_delivery},
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(Incident).where(
                Incident.tenant_id == tenant_id,
                Incident.source == "github_actions",
                Incident.external_id == external_id,
            )
        )
        if existing is None:
            raise
        return JSONResponse(
            {"status": "duplicate", "incident_id": str(existing.id)}, status_code=200
        )
    return JSONResponse({"status": "created", "incident_id": str(incident.id)}, status_code=201)
