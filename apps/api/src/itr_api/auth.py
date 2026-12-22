"""OIDC token validation and tenant-scoped identity resolution."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, Header, Request
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from itr_api.database import get_session
from itr_api.errors import ApiError
from itr_api.models import AuditEvent, User


@dataclass(frozen=True)
class Principal:
    """Authenticated actor and tenant used for all resource queries."""

    tenant_id: UUID
    actor_id: UUID
    role: str


async def get_principal(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    """Resolve development headers or verify an OIDC bearer token.

    Development headers are accepted only in the local development mode. Other
    environments require issuer, audience, JWKS configuration, and a matching
    tenant membership row.
    """
    settings = request.app.state.settings
    if settings.env == "development":
        try:
            tenant_id = UUID(request.headers["X-Tenant-ID"])
            actor_id = UUID(request.headers["X-Actor-ID"])
        except (KeyError, ValueError) as error:
            raise ApiError(
                code="AUTHENTICATION_REQUIRED",
                message="Provide valid development tenant and actor identifiers.",
                status_code=401,
            ) from error
        return Principal(tenant_id=tenant_id, actor_id=actor_id, role="ENGINEER")

    jwks = request.app.state.oidc_jwks
    if not settings.oidc_issuer or not settings.oidc_audience or jwks is None:
        raise ApiError(
            code="OIDC_AUTHENTICATION_NOT_CONFIGURED",
            message="Incident APIs require the configured OIDC identity provider.",
            status_code=503,
        )
    if not authorization:
        raise ApiError(
            code="AUTHENTICATION_REQUIRED",
            message="A valid bearer token is required.",
            status_code=401,
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiError(
            code="AUTHENTICATION_REQUIRED",
            message="A valid bearer token is required.",
            status_code=401,
        )
    try:
        signing_key = await asyncio.to_thread(jwks.get_signing_key_from_jwt, token)
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["sub", "exp", "iat", "tenant_id"]},
        )
        tenant_id = UUID(claims["tenant_id"])
        subject = claims["sub"]
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as error:
        raise ApiError(
            code="INVALID_BEARER_TOKEN",
            message="The bearer token is invalid or expired.",
            status_code=401,
        ) from error

    user = await session.scalar(
        select(User).where(User.tenant_id == tenant_id, User.external_subject == subject)
    )
    if user is None:
        raise ApiError(
            code="TENANT_MEMBERSHIP_REQUIRED",
            message="The authenticated user is not a member of this tenant.",
            status_code=403,
        )
    return Principal(tenant_id=user.tenant_id, actor_id=user.id, role=user.role)


def require_roles(*allowed_roles: str) -> Callable[..., Awaitable[None]]:
    """Build a dependency that restricts an action to approved tenant roles."""

    async def check_role(
        request: Request,
        principal: Principal = Depends(get_principal),
        session: AsyncSession = Depends(get_session),
    ) -> None:
        if principal.role not in allowed_roles:
            raw_resource_id = request.path_params.get("incident_id")
            try:
                resource_id = UUID(str(raw_resource_id)) if raw_resource_id else uuid4()
            except ValueError:
                resource_id = uuid4()
            session.add(
                AuditEvent(
                    tenant_id=principal.tenant_id,
                    actor_id=principal.actor_id,
                    action="AUTHORIZATION_DENIED",
                    resource_type="incident",
                    resource_id=resource_id,
                    correlation_id=getattr(request.state, "correlation_id", ""),
                    details={
                        "method": request.method,
                        "path": request.url.path,
                        "role": principal.role,
                    },
                )
            )
            await session.commit()
            raise ApiError(
                code="INSUFFICIENT_ROLE",
                message="The account does not have permission for this action.",
                status_code=403,
            )

    return check_role


def create_jwks_client(jwks_url: str | None) -> PyJWKClient | None:
    """Create a bounded JWKS client when an issuer endpoint is configured."""
    if not jwks_url:
        return None
    return PyJWKClient(jwks_url, cache_keys=True, timeout=5)
