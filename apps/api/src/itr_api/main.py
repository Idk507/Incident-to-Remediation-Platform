"""FastAPI application factory and health endpoints."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from codex_adapter import CodexSessionManager
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
)
from opentelemetry.trace import Span
from starlette.middleware.base import RequestResponseEndpoint

from itr_api.auth import create_jwks_client
from itr_api.database import (
    check_database,
    create_engine,
    create_session_factory,
    dispose_engine,
)
from itr_api.errors import ApiError
from itr_api.github_webhook import router as github_webhook_router
from itr_api.incidents import router as incident_router
from itr_api.investigations import router as investigation_router
from itr_api.investigations import start_router as investigation_start_router
from itr_api.logging_config import configure_logging
from itr_api.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def sanitize_request_span(span: Span, scope: dict[str, object]) -> None:
    """Keep query strings out of exported request URL attributes."""
    path = scope.get("path")
    if isinstance(path, str):
        span.set_attribute("http.url", path)
        span.set_attribute("http.target", path)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API with injected settings for deterministic tests."""
    config = settings or get_settings()
    configure_logging(config.log_level)
    engine = create_engine(config.database_url)
    tracer_provider = TracerProvider(
        resource=Resource.create(
            {"service.name": "incident-remediation-api", "deployment.environment": config.env}
        )
    )
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.getenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT"
    )
    if otlp_endpoint:
        tracer_provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint, timeout=2))
        )
    else:
        logger.info("otel.exporter_not_configured", extra={"environment": config.env})

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info("api.starting", extra={"environment": config.env})
        app.state.codex_manager.schedule_recovery()
        yield
        await app.state.codex_manager.close()
        await dispose_engine(engine)
        tracer_provider.shutdown()

    app = FastAPI(title="Incident-to-Remediation API", version="0.1.0", lifespan=lifespan)
    app.state.engine = engine
    app.state.settings = config
    app.state.session_factory = create_session_factory(engine)
    app.state.codex_manager = CodexSessionManager(
        workspace=config.codex_workspace,
        database_url=config.database_url,
        session_factory=app.state.session_factory,
        timeout_seconds=config.codex_timeout_seconds,
        max_concurrent=config.codex_max_concurrent,
    )
    app.state.oidc_jwks = create_jwks_client(config.oidc_jwks_url)
    app.state.tracer_provider = tracer_provider
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=tracer_provider,
        server_request_hook=sanitize_request_span,
    )
    app.include_router(incident_router)
    app.include_router(github_webhook_router)
    app.include_router(investigation_start_router)
    app.include_router(investigation_router)

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={
                "error": {"code": error.code, "message": error.message},
                "correlation_id": getattr(request.state, "correlation_id", None),
            },
        )

    @app.middleware("http")
    async def correlation_id(request: Request, call_next: RequestResponseEndpoint) -> Response:
        raw_id = request.headers.get("X-Correlation-ID")
        try:
            request_id = str(UUID(raw_id)) if raw_id else str(uuid4())
        except ValueError:
            request_id = str(uuid4())
        request.state.correlation_id = request_id
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request_id
        return response

    @app.get("/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def ready(request: Request) -> JSONResponse:
        try:
            async with asyncio.timeout(config.database_timeout_seconds):
                await check_database(request.app.state.engine)
        except Exception:
            logger.exception("health.database_unavailable")
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "down"},
            )
        return JSONResponse(content={"status": "ready", "database": "ok"})

    return app


app = create_app()
