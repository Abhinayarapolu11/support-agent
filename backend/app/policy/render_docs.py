"""Render help-center docs from the policy book with Jinja2.

Run `python -m app.policy.render_docs` from `backend/` to write data/kb_generated/*.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, StrictUndefined

from app.config import REPO_ROOT
from app.policy.loader import load_policies
from app.policy.models import PolicyBook


@dataclass
class RenderedDoc:
    doc_id: str
    title: str
    tier: str
    topic: str
    markdown: str


def render_docs(book: PolicyBook) -> list[RenderedDoc]:
    env = Environment(undefined=StrictUndefined)
    context = {
        "company": book.company.model_dump(),
        "tiers": {key: tier.model_dump() for key, tier in book.tiers.items()},
    }
    out: list[RenderedDoc] = []
    for doc in book.docs:
        body = env.from_string(doc.body).render(**context).strip()
        markdown = f"# {doc.title}\n\n{body}\n"
        out.append(RenderedDoc(doc_id=doc.doc_id, title=doc.title, tier=doc.tier,
                               topic=doc.topic, markdown=markdown))
    return out


def write_docs(docs: list[RenderedDoc], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for doc in docs:
        front = (
            "---\n"
            f"doc_id: {doc.doc_id}\n"
            f"title: {doc.title}\n"
            f"tier: {doc.tier}\n"
            f"topic: {doc.topic}\n"
            "---\n"
        )
        path = out_dir / f"{doc.doc_id}.md"
        path.write_text(front + doc.markdown, encoding="utf-8")
        paths.append(path)
    return paths


if __name__ == "__main__":
    book = load_policies(REPO_ROOT / "data" / "policies.yaml")
    written = write_docs(render_docs(book), REPO_ROOT / "data" / "kb_generated")
    print(f"wrote {len(written)} docs")
