"""Load and validate data/policies.yaml."""
from __future__ import annotations

from pathlib import Path

import yaml

from app.policy.models import PolicyBook

REQUIRED_TIERS = {"free", "pro", "enterprise"}


def load_policies(path: Path) -> PolicyBook:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    book = PolicyBook.model_validate(raw)

    if set(book.tiers) != REQUIRED_TIERS:
        raise ValueError(f"tiers must be exactly {sorted(REQUIRED_TIERS)}, got {sorted(book.tiers)}")
    for key, tier in book.tiers.items():
        if tier.name != key:
            raise ValueError(f"tier key {key!r} has name {tier.name!r}")

    seen: set[str] = set()
    for doc in book.docs:
        if doc.doc_id in seen:
            raise ValueError(f"duplicate doc_id {doc.doc_id!r}")
        seen.add(doc.doc_id)

    return book
