"""Text normalisation."""
from __future__ import annotations

import re
import unicodedata

_QUOTES = {
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
}
_WS_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for src, dst in _QUOTES.items():
        text = text.replace(src, dst)
    return _WS_RE.sub(" ", text).strip()
