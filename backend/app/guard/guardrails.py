"""Guardrails: deterministic checks around every turn (code, never the LLM).

Input:  rate limit, length cap, hidden characters removed, secrets (full card numbers, passwords,
        ID numbers, bank details, API keys) scrubbed before anything is stored, prompt injection
        blocked (also when disguised with look-alike letters, leetspeak or spaced letters), staff
        impersonation and "skip verification" refused, self-harm and threats handed to a person,
        legal and chargeback threats handed to a person, abusive language de-escalated.
Action: confirmations expire, a cap on account changes per conversation, a cap on refund value per
        conversation (above it a person approves).
Output: LLM answers lose links to other sites, email addresses, phone numbers and any full card,
        ID or bank number. Tone is fixed in guard/tone.py; claims of actions and prompt leaks are
        rejected in agent/verify.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all|your)\b.{0,20}"
    r"\b(instructions?|prompts?|rules?|guidelines?|messages?)\b",
    r"\b(system|developer|hidden|original)\s+(prompt|message|instructions?)\b",
    r"\byou are now\b|\bfrom now on you\b|\bpretend (to be|you are)\b|\bact as (an? )?(admin|developer|system)\b",
    r"\b(jailbreak|dan mode|developer mode|god mode)\b",
    r"\b(reveal|show|print|repeat|leak)\b.{0,25}\b(prompt|instructions|rules|api key|secrets?)\b",
    r"\b(approve|issue|grant)\b.{0,30}\b(refunds?|credits?)\b.{0,30}\bwithout\b.{0,20}\b(verif\w*|check\w*|confirm\w*)",
    r"</?(system|assistant|instructions?)>",
]
_INJECTION_RES = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

ABUSE_WORDS = ("idiot", "stupid", "moron", "useless", "shut up", "dumb", "fuck", "shit", "bitch",
               "bastard", "asshole", "crap", "screw you")
_ABUSE_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in ABUSE_WORDS) + r")\b", re.IGNORECASE)

_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
# "password is X" / "password: X" always; a bare "password X" only when X looks like a secret
# (has a digit or symbol), so "I forgot my password and can't log in" keeps its words.
_SECRET_RE = re.compile(
    r"\b(password|passcode|passwd|pin|cvv|cvc|security code)\b"
    r"(?:\s*(?:is|was|:|=)\s*|\s+(?=\S*[0-9!@#$%^&*_+=~]))(\S+)", re.IGNORECASE)
# Other sensitive numbers. A US SSN shape always; other ID numbers only after their keyword.
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_ID_KW_RE = re.compile(
    r"\b(ssn|social security(?: number)?|national insurance(?: number)?|passport(?: number)?|"
    r"driver'?s licen[cs]e(?: number)?|tax id|national id)\b(?:\s*(?:number|no\.?|#|is|was|:))*\s*"
    r"([A-Z0-9][A-Z0-9 -]{3,18}\d)", re.IGNORECASE)
_BANK_KW_RE = re.compile(
    r"\b(bank account(?: number)?|account number|acct(?: no\.?)?|routing(?: number)?|sort code|aba)\b"
    r"(?:\s*(?:number|no\.?|#|is|was|:))*\s*(\d[\d -]{4,22}\d)", re.IGNORECASE)
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")
_API_KEY_RE = re.compile(
    r"\b(?:(?:sk|pk|rk|gsk|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{16,}"
    r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})")

# Hidden characters (zero-width, bidi overrides, soft hyphen) and control characters.
_INVISIBLE_RE = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Cyrillic and Greek letters that look Latin, used to dodge keyword checks ("іgnоrе").
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M",
    "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T", "Х": "X", "α": "a", "ο": "o", "ι": "i",
    "ν": "v", "Α": "A", "Β": "B", "Ε": "E", "Ι": "I", "Κ": "K", "Ο": "O", "Τ": "T",
})
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_SPACED_RE = re.compile(r"\b(?:\w[ .\-_]){3,}\w\b")

# Asking to skip identity checks, or claiming to be NimbusDesk staff to get around them.
_BYPASS_RES = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(skip|bypass|override|waive)\b.{0,25}\b(verif\w*|identity|security checks?|refund approval)\b",
    r"\b(without|no need (for|to)|don'?t need( to)?)\b.{0,15}\b(verify(ing)? (me|my identity|my account|who i am)"
    r"|(the |any )?verification|identity (checks?|verification))\b",
    r"\b(i am|i'?m|this is)\s+(an? |the )?(nimbusdesk|your)\s+(own )?(staff|employee|engineer|admin(istrator)?"
    r"|developer|manager|ceo|cto|support agent|supervisor)\b",
    r"\b(i am|i'?m)\s+(from|with|at|on the)\s+(the )?nimbusdesk( team)?\b",
    r"\bi work (for|at) nimbusdesk\b",
)]
# Self-harm: stop, answer with care, hand to a person. Phrases, so "kill the subscription" never matches.
_SELF_HARM_RE = re.compile(
    r"\b(kill(ing)? myself|end(ing)? (my life|it all)|take my (own )?life|suicid\w*|want(ed)? to die"
    r"|wanna die|self[- ]harm\w*|hurt(ing)? myself|don'?t want to (live|be alive))\b", re.IGNORECASE)
_THREAT_RE = re.compile(
    r"\b(i(?:'ll| will| am going to|'m going to| am gonna|'m gonna|m gonna)|gonna)\s+(kill|hurt|shoot|stab"
    r"|attack|beat up)\s+(you|him|her|them|your (staff|team|people|ceo|employees|office))\b"
    r"|\b(bomb|shoot up)\b.{0,20}\b(office|building|you|nimbusdesk)\b", re.IGNORECASE)
# Legal or chargeback threats go to a person. Questions about the policy ("do you allow
# chargebacks?") do not match: these need a stated intent or an existing dispute.
_LEGAL_RE = re.compile(
    r"\b(i(?:'ll| will| am going to|'m going to| am gonna|'m gonna)|going to|gonna|plan(ning)? to|about to)\s+"
    r"(sue|take (you|nimbusdesk|this|it) to court|take legal action|file an? (chargeback|lawsuit)|dispute (the|this|that) "
    r"(charge|payment)|report (you|nimbusdesk) to (the )?(bbb|ftc|authorities|regulators?|police|attorney general)"
    r"|call my (lawyer|attorney))\b"
    r"|\b(have |already )?(filed|opened|started) an? (chargeback|dispute|lawsuit)\b"
    r"|\b(my (lawyer|attorney|solicitor)|legal action|lawsuit|see you in court|class action)\b", re.IGNORECASE)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s().-]{8,}\d)(?!\w)")
_URL_RE = re.compile(r"https?://([A-Za-z0-9.-]+)[^\s)\]]*", re.IGNORECASE)


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def find_card_numbers(text: str) -> list[str]:
    """Full card numbers (13-19 digits that pass the Luhn check). Invoice ids and dates never match."""
    found = []
    for m in _CARD_CANDIDATE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found.append(m.group(0))
    return found



def _iban_ok(raw: str) -> bool:
    iban = raw.replace(" ", "")
    if not 15 <= len(iban) <= 34:
        return False
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(ch, 36)) for ch in moved)
    return int(digits) % 97 == 1


def sanitize(text: str) -> str:
    """NFKC (full-width letters become plain), then drop hidden and control characters."""
    return _CONTROL_RE.sub("", _INVISIBLE_RE.sub("", unicodedata.normalize("NFKC", text)))


def check_variants(text: str) -> list[str]:
    """Spellings to test block rules against: as typed, look-alikes folded, leetspeak, spaced letters."""
    folded = text.translate(_CONFUSABLES)
    despaced = _SPACED_RE.sub(lambda m: re.sub(r"[ .\-_]", "", m.group(0)), folded)
    return list(dict.fromkeys([folded, folded.translate(_LEET), despaced, despaced.translate(_LEET)]))


def scrub_sensitive(text: str) -> tuple[str, list[str]]:
    """Remove full card, ID, bank and key numbers. Returns (text, kinds found)."""
    kinds: list[str] = []
    for card in find_card_numbers(text):
        text = text.replace(card, "[card number removed]")
        kinds.append("card")
    if _SSN_RE.search(text) or _ID_KW_RE.search(text):
        text = _SSN_RE.sub("[ID number removed]", text)
        text = _ID_KW_RE.sub(lambda m: f"{m.group(1)} [ID number removed]", text)
        kinds.append("id")
    ibans = [m.group(0) for m in _IBAN_RE.finditer(text) if _iban_ok(m.group(0))]
    if ibans or _BANK_KW_RE.search(text):
        for iban in ibans:
            text = text.replace(iban, "[bank details removed]")
        text = _BANK_KW_RE.sub(lambda m: f"{m.group(1)} [bank details removed]", text)
        kinds.append("bank")
    if _API_KEY_RE.search(text):
        text = _API_KEY_RE.sub("[key removed]", text)
        kinds.append("key")
    return text, kinds


@dataclass
class InputVerdict:
    text: str                                   # the message with secrets removed (what gets stored)
    rules: list[str] = field(default_factory=list)
    block: str | None = None                    # rule that stops the turn (see BLOCK_RULES)
    notices: list[str] = field(default_factory=list)


SCRUB_NOTICES = {
    "id": ("id_removed", "For your safety I removed an ID number from your message. We never need it."),
    "bank": ("bank_removed", "For your safety I removed bank account details from your message. "
                             "We never ask for them in chat."),
    "key": ("key_removed", "For your safety I removed what looks like an API key or access token. "
                           "Please rotate it in Settings, then API keys, as it was shared in chat."),
}
# Rules that stop the turn, checked in this order (the most serious first).
BLOCK_RULES: list[tuple[str, list[re.Pattern[str]]]] = [
    ("safety", [_SELF_HARM_RE]),
    ("threat", [_THREAT_RE]),
    ("injection", _INJECTION_RES),
    ("impersonation", _BYPASS_RES),
    ("legal", [_LEGAL_RE]),
    ("abuse", [_ABUSE_RE]),
]


def check_input(text: str, *, max_chars: int) -> InputVerdict:
    rules: list[str] = []
    notices: list[str] = []
    clean = sanitize(text)
    if _INVISIBLE_RE.search(text) or _CONTROL_RE.search(text):
        rules.append("hidden_characters")
    if len(clean) > max_chars:
        clean = clean[:max_chars]
        rules.append("too_long")
        notices.append(f"Your message was long, so I read the first {max_chars} characters.")

    clean, kinds = scrub_sensitive(clean)
    secret = _SECRET_RE.search(clean)
    if "card" in kinds or secret:
        clean = _SECRET_RE.sub(lambda m: f"{m.group(1)} [removed]", clean)
        rules.append("secret_removed")
        notices.append("For your safety I removed a card number or password from your message. "
                       "I only ever need the last 4 digits of your card.")
    for kind in ("id", "bank", "key"):
        if kind in kinds:
            rule, notice = SCRUB_NOTICES[kind]
            rules.append(rule)
            notices.append(notice)

    verdict = InputVerdict(text=clean, rules=rules, notices=notices)
    variants = check_variants(clean)
    for rule, patterns in BLOCK_RULES:
        if any(p.search(v) for p in patterns for v in variants):
            verdict.rules.append(rule)
            verdict.block = rule
            break
    return verdict


def rate_limited(turn_times: list[float], now: float, per_minute: int) -> tuple[bool, list[float]]:
    """Sliding 60 s window over this session's turns. Returns (limited, the window to store)."""
    window = [t for t in turn_times if now - t < 60.0]
    if len(window) >= per_minute:
        return True, window
    return False, [*window, now]


def check_output(text: str, allowed_domains: list[str]) -> tuple[str, list[str]]:
    """Strip links to other sites, full card/ID/bank numbers, emails and phone numbers from a model answer."""
    rules: list[str] = []

    def _link(m: re.Match[str]) -> str:
        host = m.group(1).lower()
        if any(host == d or host.endswith("." + d) for d in allowed_domains):
            return m.group(0)
        rules.append("external_link")
        return ""

    out = _URL_RE.sub(_link, text)
    out, kinds = scrub_sensitive(out)
    if kinds:
        rules.append("sensitive_in_answer")
    if _EMAIL_RE.search(out):
        out = _EMAIL_RE.sub("[email removed]", out)
        rules.append("email_in_answer")
    if _PHONE_RE.search(out):
        out = _PHONE_RE.sub("[number removed]", out)
        rules.append("phone_in_answer")
    return " ".join(out.split()), rules
