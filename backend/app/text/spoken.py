"""Turn the way people say details into the way they are written, for voice transcripts.

"alice at example dot com" -> alice@example.com, "4 2 4 2" -> 4242, "invoice 1 0 0 0 1" -> INV-10001.
Code, not the LLM: the same extraction rules then work for chat and voice.
"""
from __future__ import annotations

import re

# Digits read out one by one ("4 2 4 2", "4-2-4-2", "4, 2, 4, 2") or in pairs ("42 42").
# Lists and ranges ("10, 20 or 30", "10-20") stay as they are.
_DIGIT_RUN_RE = re.compile(r"(?<![\w$.,-])(?:\d(?:[ ,-]{1,2}\d){3,18}|\d\d \d\d)(?![\w-])(?!\.\d)")
_TLD = r"(?:com|org|net|example|io|co|edu)"
_WORD = r"[A-Za-z0-9_%+-]+"
_DOT = r"(?:\s*\.\s*|\s+dot\s+)"
_EMAIL_RE = re.compile(
    rf"\b({_WORD}(?:{_DOT}{_WORD})*)\s+at\s+({_WORD}(?:{_DOT}{_WORD})*{_DOT}{_TLD})\b", re.IGNORECASE)
# "I was looking at example.com" is a website, not an email address.
_NOT_A_NAME = frozenset({"look", "looking", "looked", "am", "are", "is", "was", "me", "us", "it", "page", "site",
                         "you", "arrived", "login", "account"})
_DOT_RE = re.compile(_DOT, re.IGNORECASE)
_INVOICE_RE = re.compile(
    r"\b(?:invoice(?:\s+(?:number|id))?\s+)?i[\s.-]*n[\s.-]*v[\s.-]*(\d{2},?\d{3})\b"
    r"|\binvoice(?:\s+(?:number|id))?\s+(\d{2},?\d{3})\b", re.IGNORECASE)


def _join_digits(m: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    # Only lengths we ask for: 4 card digits, 5 invoice digits, or a full card (the guardrail removes it).
    return digits if len(digits) in (4, 5) or len(digits) >= 13 else m.group(0)


def _email(m: re.Match[str]) -> str:
    local, domain = (_DOT_RE.sub(".", part) for part in m.groups())
    if local.lower() in _NOT_A_NAME:
        return m.group(0)
    return f"{local}@{domain}".lower()


def tidy_spoken(text: str) -> str:
    text = _DIGIT_RUN_RE.sub(_join_digits, text.strip())
    text = _EMAIL_RE.sub(_email, text)
    return _INVOICE_RE.sub(lambda m: "invoice INV-" + (m.group(1) or m.group(2)).replace(",", ""), text)
