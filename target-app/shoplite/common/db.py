"""Postgres access through an asyncpg connection pool, with metrics.

Why a pool: opening a Postgres connection costs a few milliseconds plus server memory.
A pool keeps N connections open and lends them out. If code borrows a connection and never
returns it (a "connection leak"), the pool runs dry and every request waits, then fails.
That is one of the incidents we will simulate, and db_pool_connections_in_use is the
metric that gives it away.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg

from shoplite.common.config import settings
from shoplite.common.errors import PoolExhaustedError
from shoplite.common.metrics import DB_POOL_IN_USE, DB_POOL_MAX, DB_QUERY_LATENCY

ACQUIRE_TIMEOUT_S = 2.0


class Database:
    def __init__(self, dsn: str = settings.database_url, max_size: int = settings.db_pool_size) -> None:
        self._dsn = dsn
        self._max_size = max_size
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self.pool = await asyncpg.create_pool(
            self._dsn, min_size=2, max_size=self._max_size, command_timeout=5
        )
        DB_POOL_MAX.labels(settings.service_name).set(self._max_size)
        # set_function: Prometheus calls in_use() each time it scrapes, so the value is always fresh
        DB_POOL_IN_USE.labels(settings.service_name).set_function(self.in_use)

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()

    def in_use(self) -> int:
        if self.pool is None:
            return 0
        return self.pool.get_size() - self.pool.get_idle_size()

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[asyncpg.Connection]:
        assert self.pool is not None, "Database.connect() was not called"
        try:
            conn = await self.pool.acquire(timeout=ACQUIRE_TIMEOUT_S)
        except TimeoutError as exc:
            raise PoolExhaustedError(
                f"timed out after {ACQUIRE_TIMEOUT_S}s waiting for a database connection "
                f"(pool in_use={self.in_use()}/{self._max_size})"
            ) from exc
        try:
            yield conn
        finally:
            await self.pool.release(conn)

    async def fetch(self, query_name: str, sql: str, *args: Any) -> list[asyncpg.Record]:
        async with self.connection() as conn:
            with DB_QUERY_LATENCY.labels(settings.service_name, query_name).time():
                return await conn.fetch(sql, *args)

    async def fetchrow(self, query_name: str, sql: str, *args: Any) -> asyncpg.Record | None:
        async with self.connection() as conn:
            with DB_QUERY_LATENCY.labels(settings.service_name, query_name).time():
                return await conn.fetchrow(sql, *args)

    async def fetchval(self, query_name: str, sql: str, *args: Any) -> Any:
        async with self.connection() as conn:
            with DB_QUERY_LATENCY.labels(settings.service_name, query_name).time():
                return await conn.fetchval(sql, *args)

    async def execute(self, query_name: str, sql: str, *args: Any) -> str:
        async with self.connection() as conn:
            with DB_QUERY_LATENCY.labels(settings.service_name, query_name).time():
                return await conn.execute(sql, *args)
