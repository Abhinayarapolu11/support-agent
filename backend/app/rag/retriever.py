"""Hybrid retrieval: vector + BM25 fused with reciprocal rank fusion."""
from __future__ import annotations

from dataclasses import dataclass

from app.rag.bm25 import BM25Index
from app.rag.chunker import Chunk
from app.rag.embedder import Embedder
from app.rag.index import InMemoryVectorIndex


@dataclass
class ScoredChunk:
    chunk: Chunk
    score: float
    vector_score: float
    bm25_score: float
    rank: int


class HybridRetriever:
    def __init__(self, vector_index: InMemoryVectorIndex, bm25_index: BM25Index, rrf_k: int = 60) -> None:
        self._vector = vector_index
        self._bm25 = bm25_index
        self._rrf_k = rrf_k

    def search(self, query: str, k: int = 3, tier: str | None = None) -> list[ScoredChunk]:
        tiers = None if tier is None else {"all", tier}
        candidates = max(k * 4, 1)
        vector_hits = self._vector.search(query, candidates, tiers)
        bm25_hits = self._bm25.search(query, candidates, tiers)

        fused: dict[str, float] = {}
        chunks: dict[str, Chunk] = {}
        bm25_scores: dict[str, float] = {}
        for hits in (vector_hits, bm25_hits):
            for rank, (chunk, _) in enumerate(hits, start=1):
                fused[chunk.chunk_id] = fused.get(chunk.chunk_id, 0.0) + 1.0 / (self._rrf_k + rank)
                chunks[chunk.chunk_id] = chunk
        for chunk, score in bm25_hits:
            bm25_scores[chunk.chunk_id] = score

        ordered = sorted(fused, key=lambda cid: (-fused[cid], cid))[:k]
        vector_scores = self._vector.score(query, ordered)
        return [
            ScoredChunk(
                chunk=chunks[cid],
                score=fused[cid],
                vector_score=vector_scores.get(cid, 0.0),
                bm25_score=bm25_scores.get(cid, 0.0),
                rank=rank,
            )
            for rank, cid in enumerate(ordered, start=1)
        ]


def build_retriever(chunks: list[Chunk], embedder: Embedder) -> HybridRetriever:
    vector = InMemoryVectorIndex(embedder)
    vector.add(chunks)
    return HybridRetriever(vector, BM25Index(chunks))
