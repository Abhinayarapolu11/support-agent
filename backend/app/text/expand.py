"""Add policy words to everyday phrasings before searching (code, not the LLM).

Customers say "money back"; the policies say "refund". BM25 and sentence picking match words,
so the search query gets the policy word appended. The customer's text is never changed.
"""
from __future__ import annotations

import re

# everyday phrase (regex) -> policy words to add
SYNONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bmoney back\b|\breimburse|\bcharge ?back\b|\bpay(?:ment)? back\b", re.I), "refund"),
    (re.compile(r"\bdowngrad|\bupgrad|\bswitch (?:my )?plan", re.I), "plan change"),
    (re.compile(r"\bclose (?:my )?account\b|\bstop (?:my )?subscription\b|\bunsubscribe\b", re.I), "cancel cancellation"),
    (re.compile(r"\btwo[- ]factor\b|\bauthenticator\b|\b2 ?fa\b|\bmfa\b", re.I), "2FA two-factor"),
    (re.compile(r"\bdowntime\b|\boutage\b|\bavailability\b", re.I), "uptime SLA"),
    (re.compile(r"\bhow fast\b|\bresponse time\b|\bwait(?:ing)? time\b", re.I), "first response SLA"),
    (re.compile(r"\bbill(?:ed|ing)?\b|\bpaid\b|\bcharged\b", re.I), "invoice"),
    (re.compile(r"\bis (?:this|nimbus ?desk) (?:a |an )?(?:real|fake|demo|fictional)\b", re.I),
     "NimbusDesk demo fictional company"),
    (re.compile(r"\bthis (?:app|site|website|company|product)\b", re.I), "NimbusDesk help-desk software"),
    (re.compile(r"\bwhat can (?:you|this assistant|the assistant) (?:do|help)(?: me)?(?: with)?(?: for me)?\W*$", re.I),
     "NimbusDesk support assistant answers questions"),
]


def expand_query(text: str) -> str:
    extra = [words for pattern, words in SYNONYMS if pattern.search(text)]
    return f"{text} {' '.join(extra)}" if extra else text
