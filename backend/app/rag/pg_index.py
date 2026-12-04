"""pgvector index with the same search/score API as InMemoryVectorIndex.

Reconnects once when the connection has gone stale (e.g. Neon closing an idle connection).
"""
from __future__ import annotations

from typing import Callable, TypeVar

import psycopg
from pgvector.psycopg import register_vector

from app.rag.chunker import Chunk
from app.rag.embedder import Embedder

T = TypeVar("T")


class PgVectorIndex:
    def __init__(self, dsn: str, embedder: Embedder, table: str = "chunks") -> None:
        self._dsn = dsn
        self._embedder = embedder
        self._table = table
        self._conn: psycopg.Connection | None = None
        self._connect()

    def _connect(self) -> psycopg.Connection:
        conn = psycopg.connect(self._dsn, autocommit=True)
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(conn)
        self._conn = conn
        return conn

    def _run(self, op: Callable[[psycopg.Connection], T]) -> T:
        conn = self._conn if self._conn is not None and not self._conn.closed else self._connect()
        try:
            return op(conn)
        except psycopg.OperationalError:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - it is already broken
                pass
            return op(self._connect())

    def reset(self) -> None:
        def op(conn: psycopg.Connection) -> None:
            conn.execute(f"DROP TABLE IF EXISTS {self._table}")
            conn.execute(
                f"""CREATE TABLE {self._table} (
                        chunk_id text PRIMARY KEY,
                        doc_id text NOT NULL,
                        title text NOT NULL,
                        tier text NOT NULL,
                        topic text NOT NULL,
                        heading text NOT NULL,
                        text text NOT NULL,
                        embedding vector({self._embedder.dim}) NOT NULL)"""
            )

        self._run(op)

    def add(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        vectors = self._embedder.embed([c.text for c in chunks])

        def op(conn: psycopg.Connection) -> None:
            with conn.cursor() as cur:
                for chunk, vector in zip(chunks, vectors):
                    cur.execute(
                        f"""INSERT INTO {self._table}
                            (chunk_id, doc_id, title, tier, topic, heading, text, embedding)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (chunk_id) DO NOTHING""",
                        (chunk.chunk_id, chunk.doc_id, chunk.title, chunk.tier, chunk.topic,
                         chunk.heading, chunk.text, vector),
                    )

        self._run(op)

    def search(self, query: str, k: int, tiers: set[str] | None = None) -> list[tuple[Chunk, float]]:
        q = self._embedder.embed([query])[0]
        sql = (f"SELECT chunk_id, doc_id, title, tier, topic, heading, text, "
               f"1 - (embedding <=> %s) AS sim FROM {self._table}")
        params: list = [q]
        if tiers is not None:
            sql += " WHERE tier = ANY(%s)"
            params.append(list(tiers))
        sql += " ORDER BY embedding <=> %s, chunk_id LIMIT %s"
        params.extend([q, k])
        rows = self._run(lambda conn: conn.execute(sql, params).fetchall())
        return [(self._chunk(row[:7]), float(row[7])) for row in rows]

    def score(self, query: str, chunk_ids: list[str]) -> dict[str, float]:
        if not chunk_ids:
            return {}
        q = self._embedder.embed([query])[0]
        rows = self._run(lambda conn: conn.execute(
            f"SELECT chunk_id, 1 - (embedding <=> %s) FROM {self._table} WHERE chunk_id = ANY(%s)",
            (q, list(chunk_ids)),
        ).fetchall())
        return {row[0]: float(row[1]) for row in rows}

    @staticmethod
    def _chunk(row: tuple) -> Chunk:
        chunk_id, doc_id, title, tier, topic, heading, text = row
        return Chunk(chunk_id=chunk_id, doc_id=doc_id, title=title, tier=tier, topic=topic,
                     heading=heading, text=text)
