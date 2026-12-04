"""Per-turn trace: spans with latency, tokens and cost."""
from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from app.llm.base import LLMMessage, LLMResult
from app.llm.pricing import ModelPrice, estimate_cost


@dataclass
class Span:
    span_id: str
    name: str
    kind: str
    start_ms: float
    end_ms: float | None = None
    status: str = "ok"
    meta: dict = field(default_factory=dict)
    parent_id: str | None = None


class Tracer:
    def __init__(self, turn_id: str, session_id: str, mode: str = "chat",
                 clock: Callable[[], float] = time.perf_counter) -> None:
        self.turn_id = turn_id
        self.session_id = session_id
        self.mode = mode
        self._clock = clock
        self._t0 = clock()
        self._spans: list[Span] = []
        self._scopes: list[str] = []     # open "scope" spans; new spans nest under the latest
        self.outcome: dict = {}          # turn summary for the console (intent, source, escalation)

    def _now_ms(self) -> float:
        return (self._clock() - self._t0) * 1000

    def _new_span(self, name: str, kind: str, start_ms: float) -> Span:
        span = Span(span_id=uuid.uuid4().hex, name=name, kind=kind, start_ms=start_ms,
                    parent_id=self._scopes[-1] if self._scopes else None)
        self._spans.append(span)
        return span

    @contextmanager
    def span(self, name: str, kind: str, scope: bool = False) -> Iterator[Span]:
        """A timed span. With scope=True, spans created inside it get it as their parent."""
        span = self._new_span(name, kind, self._now_ms())
        if scope:
            self._scopes.append(span.span_id)
        try:
            yield span
        except BaseException:
            span.status = "error"
            raise
        finally:
            span.end_ms = self._now_ms()
            if scope and span.span_id in self._scopes:
                self._scopes.remove(span.span_id)

    def add_llm(self, name: str, result: LLMResult, price: ModelPrice,
                prompt: list[LLMMessage] | None = None) -> Span:
        end = self._now_ms()
        span = self._new_span(name, "llm", end - result.latency_ms)
        span.end_ms = end
        cost_est, cost_actual = estimate_cost(result.usage, price)
        span.meta = {
            "provider": result.provider,
            "model": result.model,
            "purpose": name,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "cached_tokens": result.usage.cached_tokens,
            "estimated": result.usage.estimated,
            "cost_usd_est": cost_est,
            "cost_usd_actual": cost_actual,
            "prompt": [{"role": m.role, "content": m.content} for m in (prompt or [])],
            "response": result.text,
        }
        return span

    def add_llm_failure(self, name: str, attempts: list[tuple[str, str]]) -> Span:
        now = self._now_ms()
        span = self._new_span(name, "llm", now)
        span.end_ms = now
        span.status = "error"
        span.meta = {"purpose": name, "attempts": [{"provider": p, "reason": r} for p, r in attempts]}
        return span

    def to_dict(self) -> dict:
        now = self._now_ms()
        spans_out = []
        for s in self._spans:
            end = s.end_ms if s.end_ms is not None else now
            spans_out.append({
                "span_id": s.span_id,
                "name": s.name,
                "kind": s.kind,
                "start_ms": s.start_ms,
                "end_ms": end,
                "latency_ms": end - s.start_ms,
                "status": s.status,
                "meta": s.meta,
                "parent_id": s.parent_id,
            })

        llm_ok = [s for s in self._spans if s.kind == "llm" and s.status == "ok"]
        totals = {
            "latency_ms": now,
            "llm_calls": len(llm_ok),
            "input_tokens": sum(s.meta["input_tokens"] for s in llm_ok),
            "output_tokens": sum(s.meta["output_tokens"] for s in llm_ok),
            "cached_tokens": sum(s.meta["cached_tokens"] for s in llm_ok),
            "cost_usd_est": sum(s.meta["cost_usd_est"] for s in llm_ok),
            "cost_usd_actual": sum(s.meta["cost_usd_actual"] for s in llm_ok),
            "tool_calls": sum(1 for s in self._spans if s.kind == "tool"),
            "code_steps": sum(1 for s in self._spans if s.kind in ("code", "retrieval")),
            "llm_steps": sum(1 for s in self._spans if s.kind == "llm"),
        }
        return {
            "turn_id": self.turn_id,
            "session_id": self.session_id,
            "mode": self.mode,
            "spans": spans_out,
            "totals": totals,
            "outcome": self.outcome,
        }
