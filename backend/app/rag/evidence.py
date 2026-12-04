"""Pick the sentences that answer a question, for the LLM prompt."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.rag.bm25 import tokenize
from app.rag.retriever import ScoredChunk

_MARKER_RE = re.compile(r"^\s*(?:#+\s*|[-*]\s+|\d+\.\s+)")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class EvidenceItem:
    eid: str
    chunk_id: str
    doc_id: str
    title: str
    text: str


def approx_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for raw_line in text.splitlines():
        line = _MARKER_RE.sub("", raw_line).strip()
        if not line:
            continue
        for part in _SENTENCE_SPLIT_RE.split(line):
            part = part.strip()
            if part:
                sentences.append(part)
    return sentences


def select_evidence(query: str, results: list[ScoredChunk],
                    max_tokens: int = 400, max_items: int = 6) -> list[EvidenceItem]:
    if not results:
        return []
    query_terms = set(tokenize(query))

    # (score, chunk rank index, sentence index, sentence text, chunk)
    candidates: list[tuple[int, int, int, str, ScoredChunk]] = []
    for r_idx, result in enumerate(results):
        for j, sentence in enumerate(split_sentences(result.chunk.text)):
            score = len(query_terms & set(tokenize(sentence)))
            candidates.append((score, r_idx, j, sentence, result))

    ordered = sorted(candidates, key=lambda c: (-c[0], c[1], c[2]))
    kept: list[tuple[int, int, str, ScoredChunk]] = []
    running = 0
    for score, r_idx, j, sentence, result in ordered:
        if len(kept) >= max_items:
            break
        if score <= 0:
            continue
        cost = approx_tokens(sentence)
        if running + cost > max_tokens:
            continue
        kept.append((r_idx, j, sentence, result))
        running += cost

    if not kept:
        if not candidates:
            return []
        first = candidates[0]
        kept = [(0, 0, first[3], first[4])]

    kept.sort(key=lambda k: (k[0], k[1]))
    return [
        EvidenceItem(
            eid=f"E{i}",
            chunk_id=result.chunk.chunk_id,
            doc_id=result.chunk.doc_id,
            title=result.chunk.title,
            text=sentence,
        )
        for i, (_, _, sentence, result) in enumerate(kept, start=1)
    ]
