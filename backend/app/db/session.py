from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Query options that libpq/Prisma understand but asyncpg rejects.
_UNSUPPORTED_QUERY_OPTIONS = ("sslmode", "pgbouncer", "connection_limit", "schema")


def build_engine(raw_url: str) -> AsyncEngine:
    url = make_url(raw_url)
    connect_args: dict[str, Any] = {}
    if url.drivername == "postgresql+asyncpg":
        sslmode = url.query.get("sslmode")
        url = url.difference_update_query(_UNSUPPORTED_QUERY_OPTIONS)
        if sslmode and sslmode != "disable":
            connect_args["ssl"] = "require"
        # Supabase's pooler (pgbouncer) does not support prepared statement caching.
        connect_args["statement_cache_size"] = 0
    return create_async_engine(url, pool_pre_ping=True, connect_args=connect_args)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session
