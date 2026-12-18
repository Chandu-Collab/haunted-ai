import asyncio

from sqlalchemy.engine import Connection

from alembic import context
from app.core.config import Settings
from app.db.session import build_engine
from app.models import Base

target_metadata = Base.metadata


def database_url() -> str:
    # Only the database URL is needed here; don't require the other app settings.
    return Settings(jwt_secret="x" * 32).database_url


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = build_engine(database_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
