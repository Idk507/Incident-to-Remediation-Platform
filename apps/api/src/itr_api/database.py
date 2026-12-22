"""Database engine lifecycle and readiness query."""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str) -> AsyncEngine:
    """Create an async SQLAlchemy engine for the configured database URL."""
    return create_async_engine(database_url, pool_pre_ping=True)


async def check_database(engine: AsyncEngine) -> None:
    """Raise when the database cannot execute a trivial query."""
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose_engine(engine: AsyncEngine) -> None:
    """Release pooled database connections."""
    await engine.dispose()


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory bound to the application engine."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Yield a managed connection for application dependencies."""
    async with engine.connect() as connection:
        yield connection


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield one request-scoped SQLAlchemy session."""
    async with request.app.state.session_factory() as session:
        yield session
