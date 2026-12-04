"""Postgres session store.

Connects lazily (the app can start without a database) and reconnects once when a connection
has gone stale, e.g. after Neon closes an idle connection.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from typing import Awaitable, Callable, TypeVar

import psycopg
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.agent.state import SessionState
from app.session.store import session_summary

T = TypeVar("T")

_SETUP = [
    """CREATE TABLE IF NOT EXISTS sessions (
           session_id text PRIMARY KEY,
           state jsonb NOT NULL,
           updated_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS traces (
           id bigserial PRIMARY KEY,
           session_id text NOT NULL,
           trace jsonb NOT NULL,
           created_at timestamptz NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS sessions_updated_at ON sessions (updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS traces_created_at ON traces (created_at)",
]


class PgSessionStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: AsyncConnection | None = None
        self._lock = asyncio.Lock()

    @classmethod
    async def connect(cls, dsn: str) -> "PgSessionStore":
        store = cls(dsn)
        await store._ready()
        return store

    async def _ready(self) -> AsyncConnection:
        async with self._lock:
            if self._conn is None or self._conn.closed:
                conn = await AsyncConnection.connect(self._dsn, autocommit=True)
                for statement in _SETUP:
                    await conn.execute(statement)
                self._conn = conn
        return self._conn

    async def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                await conn.close()
            except Exception:  # noqa: BLE001 - it is already broken
                pass

    async def _run(self, op: Callable[[AsyncConnection], Awaitable[T]]) -> T:
        """Run `op`, reconnecting and retrying once if the connection is dead."""
        try:
            return await op(await self._ready())
        except psycopg.OperationalError:
            await self._drop()
            return await op(await self._ready())

    async def close(self) -> None:
        await self._drop()

    async def create(self) -> SessionState:
        state = SessionState(session_id=uuid.uuid4().hex, created_at=time.time())
        await self.save(state)
        return state

    async def get(self, session_id: str) -> SessionState | None:
        async def op(conn: AsyncConnection) -> SessionState | None:
            cur = await conn.execute("SELECT state FROM sessions WHERE session_id = %s", (session_id,))
            row = await cur.fetchone()
            return None if row is None else SessionState.model_validate(row[0])

        return await self._run(op)

    async def save(self, state: SessionState) -> None:
        payload = Jsonb(state.model_dump(mode="json"))

        async def op(conn: AsyncConnection) -> None:
            await conn.execute(
                """INSERT INTO sessions (session_id, state, updated_at) VALUES (%s, %s, now())
                   ON CONFLICT (session_id) DO UPDATE SET state = EXCLUDED.state, updated_at = now()""",
                (state.session_id, payload),
            )

        await self._run(op)

    async def append_trace(self, session_id: str, trace: dict) -> None:
        async def op(conn: AsyncConnection) -> None:
            await conn.execute("INSERT INTO traces (session_id, trace) VALUES (%s, %s)",
                               (session_id, Jsonb(trace)))

        await self._run(op)

    async def list_sessions(self, limit: int = 50) -> list[dict]:
        async def op(conn: AsyncConnection) -> list[dict]:
            cur = await conn.execute(
                "SELECT state, extract(epoch FROM updated_at) FROM sessions "
                "ORDER BY updated_at DESC LIMIT %s", (limit,))
            return [session_summary(SessionState.model_validate(row[0]), float(row[1]))
                    for row in await cur.fetchall()]

        return await self._run(op)

    async def recent_traces(self, limit: int = 500, since: float | None = None) -> list[dict]:
        async def op(conn: AsyncConnection) -> list[dict]:
            sql = "SELECT trace, extract(epoch FROM created_at) FROM traces"
            params: list = []
            if since is not None:
                sql += " WHERE created_at > to_timestamp(%s)"
                params.append(since)
            sql += " ORDER BY id DESC LIMIT %s"
            params.append(limit)
            cur = await conn.execute(sql, params)
            return [{**row[0], "recorded_at": float(row[1])} for row in await cur.fetchall()]

        return await self._run(op)

    async def list_traces(self, session_id: str) -> list[dict]:
        async def op(conn: AsyncConnection) -> list[dict]:
            cur = await conn.execute("SELECT trace FROM traces WHERE session_id = %s ORDER BY id",
                                     (session_id,))
            return [row[0] for row in await cur.fetchall()]

        return await self._run(op)
