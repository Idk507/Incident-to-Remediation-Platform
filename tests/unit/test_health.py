"""Health route and correlation identifier tests."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from itr_api.errors import ApiError
from itr_api.main import create_app
from itr_api.settings import Settings


@pytest.mark.asyncio
async def test_health_routes_report_database_and_liveness(tmp_path) -> None:
    """Liveness remains available and readiness verifies the configured database."""
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'ready.db'}"
    app = create_app(Settings(database_url=database_url, env_file=None))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        live = await client.get("/health/live")
        ready = await client.get("/health/ready")

    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "ok"}
    assert live.headers["x-correlation-id"]
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_readiness_fails_when_database_is_unavailable() -> None:
    """Readiness reports 503 when the configured dependency cannot connect."""
    app = create_app(Settings(database_url="postgresql+asyncpg://bad:bad@127.0.0.1:1/missing"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_invalid_correlation_id_is_replaced() -> None:
    """Malformed caller-supplied correlation IDs cannot poison downstream traces."""
    app = create_app(Settings(database_url="sqlite+aiosqlite:///:memory:"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/live", headers={"X-Correlation-ID": "bad"})

    assert response.status_code == 200
    assert response.headers["x-correlation-id"] != "bad"
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_readiness_times_out(monkeypatch) -> None:
    """Readiness returns promptly when the database probe stalls."""

    async def stalled_probe(_engine) -> None:
        await asyncio.sleep(1)

    monkeypatch.setattr("itr_api.main.check_database", stalled_probe)
    app = create_app(
        Settings(database_url="sqlite+aiosqlite:///:memory:", database_timeout_seconds=0.01)
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "down"
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_api_errors_use_stable_payload() -> None:
    """Expected application errors return a typed payload and request ID."""
    app = create_app(Settings(env="test", database_url="sqlite+aiosqlite:///:memory:"))

    async def fail() -> None:
        raise ApiError(
            code="example_failure", message="The requested action failed.", status_code=409
        )

    app.add_api_route("/test-error", fail)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/test-error")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "example_failure"
    assert response.json()["correlation_id"] == response.headers["x-correlation-id"]
    await app.state.engine.dispose()
