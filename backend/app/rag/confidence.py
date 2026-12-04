"""Retrieval confidence gate.

With the question (`query`), a keyword hit only counts when a *content* word of the question appears
in a retrieved chunk. Generic English words ("who", "many", "into", "have") are ignored, so
"Translate good morning into Japanese" no longer looks relevant because a policy says "good
standing". Then:
  high    top vector score >= high
  medium  >= 2 content words matched and top vector >= low,
          or 1 content word matched and top vector >= mid
  low     anything else
Without `query` the original rule applies (any BM25 hit counts), for callers that only have scores.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.rag.bm25 import STOPWORDS, tokenize
from app.rag.retriever import ScoredChunk

# General English function words, on top of the BM25 stopwords. Deliberately not topic words:
# "plan", "time" or "change" can be real support words, so they still count as content.
FUNCTION_WORDS: frozenset[str] = STOPWORDS | frozenset({
    "who", "whom", "whose", "which", "where", "when", "why", "there", "here", "have", "has", "had",
    "get", "got", "gets", "many", "much", "more", "most", "some", "any", "all", "into", "onto", "out",
    "up", "down", "over", "under", "than", "then", "so", "too", "very", "just", "also", "not", "no",
    "will", "would", "should", "could", "may", "might", "must", "shall", "am", "been", "being",
    "did", "done", "its", "their", "them", "they", "he", "she", "his", "her", "him", "us", "s", "t",
    "d", "ll", "m", "re", "ve", "im", "dont", "cant", "these", "those", "such", "own", "same", "other",
    "only", "each", "few", "both", "again", "once", "while", "until", "because", "though", "yet",
    "let", "lets", "make", "give", "tell", "want", "need", "like", "know", "think", "really",
    "set",   # generic verb ("set up SSO" still matches on "sso"); added in the third data round
})


@dataclass
class Confidence:
    level: Literal["high", "medium", "low"]
    top_vector: float
    has_keyword_hit: bool
    reason: str
    matched_terms: tuple[str, ...] = ()


def content_matches(query: str, results: list[ScoredChunk]) -> tuple[str, ...]:
    """Content words of the query that appear in a retrieved chunk with a keyword score."""
    wanted = {t for t in tokenize(query) if t not in FUNCTION_WORDS and len(t) > 1}
    found: set[str] = set()
    for r in results:
        if r.bm25_score > 0:
            found |= wanted & set(tokenize(r.chunk.text))
    return tuple(sorted(found))


def assess(results: list[ScoredChunk], high: float, low: float, *,
           query: str | None = None, mid: float | None = None) -> Confidence:
    if not results:
        return Confidence("low", 0.0, False, "no_results")
    top_vector = max(r.vector_score for r in results)
    if query is None:
        has_keyword_hit = any(r.bm25_score > 0 for r in results)
        if top_vector >= high:
            return Confidence("high", top_vector, has_keyword_hit, "high_similarity")
        if top_vector >= low and has_keyword_hit:
            return Confidence("medium", top_vector, has_keyword_hit, "medium_with_keywords")
        return Confidence("low", top_vector, has_keyword_hit, "low_similarity")

    terms = content_matches(query, results)
    hit = bool(terms)
    if top_vector >= high:
        return Confidence("high", top_vector, hit, "high_similarity", terms)
    if len(terms) >= 2 and top_vector >= low:
        return Confidence("medium", top_vector, hit, "medium_with_keywords", terms)
    if len(terms) == 1 and top_vector >= (high if mid is None else mid):
        return Confidence("medium", top_vector, hit, "medium_one_keyword", terms)
    return Confidence("low", top_vector, hit, "low_similarity" if not hit else "weak_keywords", terms)
