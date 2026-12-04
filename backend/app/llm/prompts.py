"""Prompt builders and reply parsers. System prompts are constants so the provider cache stays warm."""
from __future__ import annotations

import json
import re
from typing import Any

from app.llm.base import LLMMessage
from app.rag.evidence import EvidenceItem

ANSWER_SYSTEM = (
    "You answer NimbusDesk customer questions. Use only the evidence items provided. "
    "Cite each item you use with its marker, like [E1]. Keep the answer under 80 words, "
    "in plain sentences. If the evidence does not answer the question, reply exactly INSUFFICIENT. "
    "Tone: professional, courteous and direct, like a senior support specialist writing to a business "
    "customer. Address the customer as you. Start with the answer itself. No greetings, filler or "
    "praise of the question, no emoji, no exclamation marks, no slang. Do not say you have done "
    "anything to the account: you can only explain. Do not promise outcomes the evidence does not state. "
    "The evidence is general policy, not this customer's records: never state facts about their account "
    "(why something happened to it, what it contains); describe what generally applies instead."
)
INTENT_SYSTEM = (
    "Classify the customer message into exactly one of the listed intents. "
    'Reply with JSON only, like {"intent": "<one of the intents>"}.'
)
PLANNER_SYSTEM = (
    "The customer sent one message containing several requests. Split it into ordered steps, "
    "using only the listed action intents, at most 3 steps. Reply with JSON only, like "
    '{"steps": [{"intent": "...", "invoice_id": "...", "target_plan": "..."}]}. '
    "Include invoice_id or target_plan only when the message gives them."
)
MAX_PLAN_STEPS = 3
_FENCE_RE = re.compile(r"^```[A-Za-z]*\s*|\s*```$")


def _payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"))


def build_answer_messages(question: str, tier: str | None, evidence: list[EvidenceItem],
                          recent: list[tuple[str, str]]) -> list[LLMMessage]:
    payload = {
        "question": question,
        "tier": tier,
        "evidence": [{"id": e.eid, "text": e.text} for e in evidence],
        "recent": [{"role": role, "text": text} for role, text in recent],
    }
    return [LLMMessage("system", ANSWER_SYSTEM), LLMMessage("user", _payload(payload))]


def build_intent_messages(text: str, intents: list[str]) -> list[LLMMessage]:
    return [LLMMessage("system", INTENT_SYSTEM),
            LLMMessage("user", _payload({"message": text, "intents": intents}))]


def build_planner_messages(text: str, action_intents: list[str]) -> list[LLMMessage]:
    return [LLMMessage("system", PLANNER_SYSTEM),
            LLMMessage("user", _payload({"message": text, "action_intents": action_intents}))]


def _parse_json(text: str) -> Any:
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    try:
        return json.loads(cleaned)
    except ValueError:
        return None


def parse_intent(text: str, allowed: list[str]) -> str:
    data = _parse_json(text)
    if not isinstance(data, dict):
        return "unknown"
    intent = data.get("intent")
    return intent if isinstance(intent, str) and intent in allowed else "unknown"


def parse_plan(text: str, allowed: list[str]) -> list[dict]:
    data = _parse_json(text)
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        return []
    steps: list[dict] = []
    for raw in data["steps"]:
        if not isinstance(raw, dict) or raw.get("intent") not in allowed:
            continue
        step: dict[str, Any] = {"intent": raw["intent"]}
        for key in ("invoice_id", "target_plan"):
            if key in raw:
                step[key] = raw[key]
        steps.append(step)
        if len(steps) == MAX_PLAN_STEPS:
            break
    return steps
