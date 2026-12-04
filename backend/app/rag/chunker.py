"""Split rendered docs into retrieval chunks."""
from __future__ import annotations

from dataclasses import dataclass

from app.policy.render_docs import RenderedDoc


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    tier: str
    topic: str
    heading: str
    text: str


def _word_count(text: str) -> int:
    return len(text.split())


def _split_sections(lines: list[str], title: str) -> list[tuple[str, list[str]]]:
    """Return (heading, lines) pairs. Text before the first '## ' belongs to the title heading."""
    sections: list[tuple[str, list[str]]] = [(title, [])]
    for line in lines:
        if line.startswith("## "):
            sections.append((line[3:].strip(), [line]))
        else:
            sections[-1][1].append(line)
    return [(heading, body) for heading, body in sections if any(l.strip() for l in body)]


def _paragraphs(lines: list[str]) -> list[list[str]]:
    """Group lines into paragraphs separated by blank lines."""
    paras: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line)
        elif current:
            paras.append(current)
            current = []
    if current:
        paras.append(current)
    return paras


def _pack(lines: list[str], max_words: int) -> list[list[str]]:
    """Greedily pack whole paragraphs into groups of at most max_words words."""
    groups: list[list[str]] = []
    current: list[str] = []
    current_words = 0
    for para in _paragraphs(lines):
        words = _word_count(" ".join(para))
        if current and current_words + words > max_words:
            groups.append(current)
            current, current_words = [], 0
        if current:
            current.append("")
        current.extend(para)
        current_words += words
    if current:
        groups.append(current)
    return groups


def chunk_markdown(doc: RenderedDoc, max_words: int = 220) -> list[Chunk]:
    lines = doc.markdown.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines = lines[1:]

    pieces: list[tuple[str, str]] = []
    for heading, body in _split_sections(lines, doc.title):
        if _word_count(" ".join(body)) > max_words:
            for group in _pack(body, max_words):
                pieces.append((heading, "\n".join(group).strip()))
        else:
            pieces.append((heading, "\n".join(body).strip()))

    chunks: list[Chunk] = []
    for i, (heading, text) in enumerate([p for p in pieces if p[1]]):
        chunks.append(Chunk(
            chunk_id=f"{doc.doc_id}#{i}",
            doc_id=doc.doc_id,
            title=doc.title,
            tier=doc.tier,
            topic=doc.topic,
            heading=heading,
            text=text,
        ))
    return chunks
