"""Intent classification: rules first, embeddings second, never an LLM."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, Field

from app.rag.embedder import Embedder
from app.text.extract import extract_entities
from app.text.normalize import normalize

INVOICE_RE = re.compile(r"\binv-\d{5}\b", re.IGNORECASE)


class IntentRule(BaseModel):
    name: str
    priority: int
    patterns: list[str] = Field(default_factory=list)
    exemplars: list[str] = Field(default_factory=list)


class IntentSpec(BaseModel):
    intents: list[IntentRule]
    action_intents: list[str] = Field(default_factory=list)
    yes_patterns: list[str] = Field(default_factory=list)
    no_patterns: list[str] = Field(default_factory=list)
    question_patterns: list[str] = Field(default_factory=list)
    request_patterns: list[str] = Field(default_factory=list)
    # Intents that an embedding match alone may choose. Anything else (escalation, account
    # actions) needs a rule or the LLM. None = every intent (used by small test specs).
    embedding_intents: list[str] | None = None


def load_intent_spec(path: Path) -> IntentSpec:
    return IntentSpec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass
class IntentResult:
    intent: str
    confidence: float
    source: Literal["rule", "embedding", "none"]
    secondary: list[str]


def _compile(patterns: list[str]) -> list[re.Pattern[str]]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


class IntentClassifier:
    def __init__(self, spec: IntentSpec, embedder: Embedder,
                 sim_threshold: float = 0.75, margin: float = 0.05) -> None:
        self._sim_threshold = sim_threshold
        self._margin = margin
        self._action = set(spec.action_intents)
        self._embedding_ok = None if spec.embedding_intents is None else set(spec.embedding_intents)
        self._rules = [
            (rule.name, _compile(rule.patterns))
            for _, rule in sorted(enumerate(spec.intents), key=lambda p: (p[1].priority, p[0]))
        ]
        self._yes = _compile(spec.yes_patterns)
        self._no = _compile(spec.no_patterns)
        self._question = _compile(spec.question_patterns)
        self._request = _compile(spec.request_patterns)

        names: list[str] = []
        texts: list[str] = []
        for rule in spec.intents:
            for exemplar in rule.exemplars:
                names.append(rule.name)
                texts.append(normalize(exemplar))
        self._exemplar_names = names
        self._embedder = embedder
        if texts:
            self._exemplar_vectors = embedder.embed(texts)
        else:
            self._exemplar_vectors = np.zeros((0, embedder.dim), dtype=np.float32)

    def classify(self, text: str, *, pending_confirmation: bool = False) -> IntentResult:
        t = normalize(text)

        if pending_confirmation:
            if any(p.search(t) for p in self._no):
                return IntentResult("confirm_no", 1.0, "rule", [])
            if any(p.search(t) for p in self._yes):
                return IntentResult("confirm_yes", 1.0, "rule", [])

        matched = [name for name, pats in self._rules if any(p.search(t) for p in pats)]
        if matched:
            primary = matched[0]
            secondary = [n for n in matched[1:] if n in self._action]
            is_question = any(p.search(t) for p in self._question)
            is_request = any(p.search(t) for p in self._request)
            if (primary in self._action and is_question and not is_request
                    and not INVOICE_RE.search(t)):
                return IntentResult("policy_question", 1.0, "rule", [])
            return IntentResult(primary, 1.0, "rule", secondary)

        entities = extract_entities(t)
        if entities.emails or entities.card_last4 or entities.invoice_ids:
            return IntentResult("provide_info", 1.0, "rule", [])

        return self._by_embedding(t)

    def _by_embedding(self, t: str) -> IntentResult:
        if not self._exemplar_names:
            return IntentResult("unknown", 0.0, "none", [])
        query = self._embedder.embed([t])[0]
        sims = self._exemplar_vectors @ query
        best: dict[str, float] = {}
        for name, sim in zip(self._exemplar_names, sims):
            best[name] = max(best.get(name, -1.0), float(sim))
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        top_name, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        allowed = self._embedding_ok is None or top_name in self._embedding_ok
        if allowed and top >= self._sim_threshold and top - second >= self._margin:
            return IntentResult(top_name, top, "embedding", [])
        return IntentResult("unknown", max(top, 0.0), "none", [])
