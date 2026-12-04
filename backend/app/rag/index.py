"""In-memory vector index with cosine similarity."""
from __future__ import annotations

import numpy as np

from app.rag.chunker import Chunk
from app.rag.embedder import Embedder


class InMemoryVectorIndex:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._chunks: list[Chunk] = []
        self._matrix = np.zeros((0, embedder.dim), dtype=np.float32)

    def add(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        vectors = self._embedder.embed([c.text for c in chunks])
        self._chunks.extend(chunks)
        self._matrix = np.vstack([self._matrix, vectors])

    def _scores(self, query: str) -> np.ndarray:
        if not self._chunks:
            return np.zeros(0, dtype=np.float32)
        q = self._embedder.embed([query])[0]
        return self._matrix @ q

    def search(self, query: str, k: int, tiers: set[str] | None = None) -> list[tuple[Chunk, float]]:
        scores = self._scores(query)
        ranked = [
            (chunk, float(scores[i]))
            for i, chunk in enumerate(self._chunks)
            if tiers is None or chunk.tier in tiers
        ]
        ranked.sort(key=lambda pair: (-pair[1], pair[0].chunk_id))
        return ranked[:k]

    def score(self, query: str, chunk_ids: list[str]) -> dict[str, float]:
        scores = self._scores(query)
        wanted = set(chunk_ids)
        return {
            chunk.chunk_id: float(scores[i])
            for i, chunk in enumerate(self._chunks)
            if chunk.chunk_id in wanted
        }
