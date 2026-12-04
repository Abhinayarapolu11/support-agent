"""Remove personal data before text reaches the LLM."""
from __future__ import annotations

import re

_LONG_CARD_RE = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.IGNORECASE)
CARD_LAST4_RE = re.compile(
    r"(?:last\s*(?:4|four)(?:\s*digits)?(?:\s*(?:are|is|:))?"
    r"|(?:card\s+)?end(?:ing|s)\s*(?:in|with)?"
    r"|\bcard(?:\s+number)?(?:\s+is)?)\s*:?\s*(\d{4})\b(?![ -]?\d)",
    re.IGNORECASE,
)

# "4242" or "card 4242" as a short reply to the card question. Not amounts, dates or invoice ids.
_BARE_FOUR_RE = re.compile(r"(?<![\w$.,/-])\d{4}(?![\w/-])(?!,\d)(?!\.\d)")
SHORT_REPLY_WORDS = 6


def _replace_group(pattern: re.Pattern[str], text: str, replacement: str) -> str:
    """Replace only capture group 1 of each match, keeping the surrounding words."""

    def _sub(match: re.Match[str]) -> str:
        start, end = match.span(1)
        whole_start = match.start()
        return text[whole_start:start] + replacement + text[end:match.end()]

    return pattern.sub(_sub, text)


def redact(text: str) -> str:
    text = _LONG_CARD_RE.sub("[CARD_NUMBER]", text)
    text = _EMAIL_RE.sub("[EMAIL]", text)
    text = _replace_group(CARD_LAST4_RE, text, "[CARD]")
    if len(text.split()) <= SHORT_REPLY_WORDS:
        text = _BARE_FOUR_RE.sub("[CARD]", text)
    return text
