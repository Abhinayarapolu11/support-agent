"""Fake LLM providers: scripted for tests, demo for LLM_MODE=fake."""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from app.llm.base import LLMError, LLMMessage, LLMResult, LLMUsage, OnToken
from app.rag.bm25 import tokenize
from app.rag.evidence import approx_tokens

_PIECE_RE = re.compile(r"\S+\s*")


@dataclass
class PartialThenError:
    text: str
    error: LLMError


async def _stream(text: str, on_token: OnToken | None, delay_s: float) -> float | None:
    """Stream text in word pieces. Returns the time of the first piece in ms (or None)."""
    start = time.perf_counter()
    first_ms: float | None = None
    for piece in _PIECE_RE.findall(text):
        if delay_s:
            await asyncio.sleep(delay_s)
        if first_ms is None:
            first_ms = (time.perf_counter() - start) * 1000
        if on_token is not None:
            await on_token(piece)
    return first_ms


class ScriptedLLM:
    def __init__(self, responses: list[Any], *, name: str = "scripted", model: str = "scripted-1",
                 token_delay_s: float = 0.0, usage: LLMUsage | None = None) -> None:
        self._responses = list(responses)
        self.name = name
        self.model = model
        self._token_delay_s = token_delay_s
        self._usage = usage
        self.calls: list[list[LLMMessage]] = []

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int,
                       temperature: float = 0.0, json_mode: bool = False,
                       on_token: OnToken | None = None) -> LLMResult:
        self.calls.append(list(messages))
        start = time.perf_counter()
        if not self._responses:
            raise LLMError("server_error", "script exhausted")
        item = self._responses.pop(0)

        if isinstance(item, LLMError):
            raise item
        if isinstance(item, PartialThenError):
            await _stream(item.text, on_token, self._token_delay_s)
            raise item.error

        if callable(item):
            text = item(messages)
        else:
            text = str(item)
        first_ms = await _stream(text, on_token, self._token_delay_s)

        usage = self._usage or LLMUsage(
            input_tokens=sum(approx_tokens(m.content) for m in messages),
            output_tokens=approx_tokens(text),
            cached_tokens=0,
            estimated=True,
        )
        return LLMResult(text=text, usage=usage, provider=self.name, model=self.model,
                         latency_ms=(time.perf_counter() - start) * 1000, first_token_ms=first_ms)


class DemoFakeLLM:
    """Deterministic stand-in used when LLM_MODE=fake. Reads the JSON payload built by prompts.py."""

    def __init__(self, name: str = "demo-fake", model: str = "demo-fake-1") -> None:
        self.name = name
        self.model = model

    def _answer_for(self, messages: list[LLMMessage]) -> str:
        payload = json.loads(messages[-1].content)
        if "evidence" in payload:
            evidence = payload["evidence"]
            if not evidence:
                return "INSUFFICIENT"
            # Quote the sentence sharing the most words with the question; ties go to the longer
            # one (headings like "Refund window" are short and say little).
            question = set(tokenize(str(payload.get("question", ""))))
            best = max(evidence, key=lambda e: (len(question & set(tokenize(e["text"]))), len(e["text"])))
            return f"{best['text']} [{best['id']}]"
        if "intents" in payload:
            return json.dumps({"intent": "unknown"})
        if "action_intents" in payload:
            return json.dumps({"steps": []})
        return ""

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int,
                       temperature: float = 0.0, json_mode: bool = False,
                       on_token: OnToken | None = None) -> LLMResult:
        start = time.perf_counter()
        text = self._answer_for(messages)
        first_ms = await _stream(text, on_token, 0.0)
        usage = LLMUsage(
            input_tokens=sum(approx_tokens(m.content) for m in messages),
            output_tokens=approx_tokens(text),
            cached_tokens=0,
            estimated=True,
        )
        return LLMResult(text=text, usage=usage, provider=self.name, model=self.model,
                         latency_ms=(time.perf_counter() - start) * 1000, first_token_ms=first_ms)
