"""Entity extraction with regexes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from app.text.redact import CARD_LAST4_RE

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.IGNORECASE)
_INVOICE_RE = re.compile(r"\binv-\d{5}\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:\.\d{2})?)")
_PLAN_RE = re.compile(r"\b(free|pro|enterprise)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Entities:
    emails: list[str]
    card_last4: str | None
    invoice_ids: list[str]
    amounts: list[Decimal]
    plans: list[str]


def _unique(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def extract_entities(text: str) -> Entities:
    emails = _unique([m.group(0).lower() for m in _EMAIL_RE.finditer(text)])
    card_match = CARD_LAST4_RE.search(text)
    card_last4 = card_match.group(1) if card_match else None
    invoice_ids = _unique([m.group(0).upper() for m in _INVOICE_RE.finditer(text)])
    amounts = [Decimal(m.group(1).replace(",", "")) for m in _AMOUNT_RE.finditer(text)]
    plans = _unique([m.group(1).lower() for m in _PLAN_RE.finditer(text)])
    return Entities(emails=emails, card_last4=card_last4, invoice_ids=invoice_ids,
                    amounts=amounts, plans=plans)
