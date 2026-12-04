"""Keyword (BM25) index."""
from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from app.rag.chunker import Chunk

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS: frozenset[str] = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "my", "i", "me", "to", "of", "and", "or",
    "what", "how", "do", "does", "for", "in", "on", "at", "can", "you", "it", "this", "that",
    "be", "with", "if", "by", "as", "from", "about", "please", "we", "our", "your",
})


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


class BM25Index:
    def __init__(self, chunks: list[Chunk]) -> None:
        self._chunks = list(chunks)
        self._bm25 = BM25Okapi([tokenize(c.text) for c in self._chunks]) if self._chunks else None

    def search(self, query: str, k: int, tiers: set[str] | None = None) -> list[tuple[Chunk, float]]:
        if self._bm25 is None:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = [
            (chunk, float(scores[i]))
            for i, chunk in enumerate(self._chunks)
            if scores[i] > 0 and (tiers is None or chunk.tier in tiers)
        ]
        ranked.sort(key=lambda pair: (-pair[1], pair[0].chunk_id))
        return ranked[:k]
