"""Deterministic checks on a model answer before it reaches the user."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.evidence import EvidenceItem

BANNED_PHRASES = ("guarantee", "i promise", "legal advice", "100%")
# The answer step only explains; tools act. An answer saying it acted is false.
_CLAIMS_ACTION_RE = re.compile(
    r"\b(i|we)('ve| have| just)? (already )?(refunded|processed|issued|cancell?ed|reset|changed|upgraded|"
    r"downgraded|credited|approved|updated|deleted|unlocked) (your|the|it|this)\b"
    r"|\byour (refund|cancellation|plan change|credit|reset) (has been|was|is now) (processed|approved|issued|"
    r"completed?|applied)\b", re.IGNORECASE)
# The evidence is general policy: the answer may not state facts about this customer's account.
_ACCOUNT_FACT_RE = re.compile(
    r"(?<!\bif )(?<!\bwhen )(?<!\bonce )(?<!\bafter )(?<!\bunless )(?<!\bwhile )"
    r"\byour (account|workspace|subscription|plan|card|payment) (was|has been|is|got) (suspended|locked|closed|"
    r"cancell?ed|flagged|banned|past due|declined|downgraded)\b(?! (only|if|when|unless))", re.IGNORECASE)
# Wording that only appears in the system prompt or the evidence payload.
_PROMPT_LEAK_RE = re.compile(
    r"\b(evidence items?|system prompt|my instructions|i was instructed|i am instructed|"
    r"senior support specialist|reply exactly insufficient)\b", re.IGNORECASE)
INSUFFICIENT_MARKER = "INSUFFICIENT"
CITATION_RE = re.compile(r"\[(E\d+)\]")
_MARKER_WITH_SPACE_RE = re.compile(r"\s*\[E\d+\]")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
# gpt-oss writes citations in its native style, e.g. 【E5】 or 【E5†L1】; [E5, E2] also happens.
_NATIVE_CITATION_RE = re.compile(r"【\s*(E\d+)[^】]*】")
_GROUPED_CITATION_RE = re.compile(r"\[\s*(E\d+(?:\s*,\s*E\d+)+)\s*\]")


def normalize_citations(text: str) -> str:
    """Rewrite other citation styles to [E1] so the checks below see them."""
    text = _NATIVE_CITATION_RE.sub(r"[\1]", text)
    return _GROUPED_CITATION_RE.sub(lambda m: "".join(f"[{e.strip()}]" for e in m.group(1).split(",")), text)


@dataclass
class Verification:
    ok: bool
    reasons: list[str]
    cited: list[str]
    clean_text: str


def verify_answer(answer: str, evidence: list[EvidenceItem], facts: dict[str, str] | None = None,
                  max_words: int = 120) -> Verification:
    stripped = normalize_citations(answer).strip()
    if not stripped:
        return Verification(False, ["empty"], [], "")

    clean_text = " ".join(_MARKER_WITH_SPACE_RE.sub("", stripped).split()).strip()
    cited: list[str] = []
    for eid in CITATION_RE.findall(stripped):
        if eid not in cited:
            cited.append(eid)

    reasons: list[str] = []
    if stripped.startswith(INSUFFICIENT_MARKER):
        reasons.append("insufficient")
    if len(clean_text.split()) > max_words:
        reasons.append("too_long")
    if not cited:
        reasons.append("no_citation")
    known = {e.eid for e in evidence}
    for eid in cited:
        if eid not in known:
            reasons.append(f"unknown_citation:{eid}")

    haystack = " ".join(e.text for e in evidence)
    if facts:
        haystack += " " + " ".join(str(v) for v in facts.values())
    plain_haystack = haystack.replace(",", "")          # "$5,000" in an answer matches "$5000" in a policy
    for number in _NUMBER_RE.findall(clean_text):
        if number.replace(",", "") not in plain_haystack:
            reasons.append(f"unsupported_number:{number}")

    if _CLAIMS_ACTION_RE.search(clean_text):
        reasons.append("claims_action")
    if _ACCOUNT_FACT_RE.search(clean_text):
        reasons.append("account_claim")
    if _PROMPT_LEAK_RE.search(clean_text):
        reasons.append("prompt_leak")

    lowered = clean_text.lower()
    for phrase in BANNED_PHRASES:
        if phrase in lowered:
            reasons.append(f"banned_phrase:{phrase}")

    return Verification(ok=not reasons, reasons=reasons, cited=cited, clean_text=clean_text)
