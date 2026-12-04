"""House tone for model answers, enforced in code (the prompt asks for it; this makes sure).

professional_tone() removes emoji, turns exclamation marks into full stops, drops filler openers
("Great question!", "Sure thing,") and spells out a few casual words. It works on the clean answer
text (citation markers already removed), so it never touches [E1] markers.
"""
from __future__ import annotations

import re

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\U0001F900-\U0001F9FF"
    "⭐⬆↔-↪⌀-⏿️‍]+"
)
FILLER_OPENERS = (
    "great question", "good question", "excellent question", "sure thing", "sure", "absolutely",
    "of course", "certainly", "no worries", "no problem", "happy to help", "glad you asked",
    "hey there", "hi there", "hey", "awesome", "great news", "totally",
)
_FILLER_RE = re.compile(
    r"^\s*(?:" + "|".join(re.escape(f) for f in FILLER_OPENERS) + r")\b[\s!.,:;-]*",
    re.IGNORECASE,
)
CASUAL_WORDS = {
    "gonna": "going to", "wanna": "want to", "gotta": "have to", "kinda": "somewhat",
    "asap": "as soon as possible", "yep": "yes", "yeah": "yes", "nope": "no", "btw": "also",
    "fyi": "for your information", "tbh": "", "lol": "", "thx": "thank you", "pls": "please",
    "plz": "please",
}
_CASUAL_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in CASUAL_WORDS) + r")\b", re.IGNORECASE)


def _casual(m: re.Match[str]) -> str:
    word = m.group(1)
    out = CASUAL_WORDS[word.lower()]
    return out[:1].upper() + out[1:] if out and word[:1].isupper() else out


def professional_tone(text: str) -> tuple[str, bool]:
    """Return (text in house tone, whether anything changed)."""
    out = _EMOJI_RE.sub("", text)
    out = re.sub(r"!+", ".", out)
    out = re.sub(r"\?\.", "?", out)
    out = _CASUAL_RE.sub(_casual, out)
    for _ in range(2):   # "Sure! Great question." loses both
        stripped = _FILLER_RE.sub("", out, count=1)
        if stripped == out:
            break
        out = stripped
    out = re.sub(r"\s+([.,;:?])", r"\1", out)
    out = re.sub(r"\.{2,}", ".", out)
    out = " ".join(out.split())
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    if not out:              # never return nothing: keep the original
        return text, False
    return out, out != " ".join(text.split())
