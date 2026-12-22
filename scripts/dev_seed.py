"""Provision a repeatable local tenant and engineer for development."""

import asyncio
from uuid import UUID

from itr_api.database import create_engine, create_session_factory
from itr_api.models import Tenant, User
from itr_api.settings import get_settings
from sqlalchemy import select

TENANT_ID = UUID("d4b5e82b-1f94-46fa-bb38-7206162fcae6")
ACTOR_ID = UUID("836ca3a3-9b7b-485d-95c3-1ca7b8b50ed8")


async def main() -> None:
    """Create local development identity records idempotently."""
    settings = get_settings()
    if settings.env != "development":
        raise SystemExit("This seed script is available only with ITR_ENV=development.")
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    async with sessions() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.id == TENANT_ID))
        if tenant is None:
            session.add(Tenant(id=TENANT_ID, name="Local development tenant"))
        user = await session.scalar(select(User).where(User.id == ACTOR_ID))
        if user is None:
            session.add(
                User(
                    id=ACTOR_ID,
                    tenant_id=TENANT_ID,
                    external_subject="local-development-user",
                    role="ENGINEER",
                )
            )
        await session.commit()
    await engine.dispose()
    print(f"Tenant ID: {TENANT_ID}")
    print(f"Actor ID: {ACTOR_ID}")


if __name__ == "__main__":
    asyncio.run(main())
