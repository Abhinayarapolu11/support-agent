"""Route LLM calls across providers with budgets, cooldowns, breakers and fallback."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app.llm.base import LLMError, LLMMessage, LLMProvider, LLMResult, OnToken
from app.llm.limits import CircuitBreaker, RateLimiter
from app.llm.pricing import ModelPrice
from app.rag.evidence import approx_tokens
from app.tools.chaos import ChaosConfig

DEFAULT_COOLDOWN_S = 20.0


@dataclass
class ProviderSlot:
    provider: LLMProvider
    limiter: RateLimiter | None
    price: ModelPrice
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)


class AllProvidersFailed(Exception):
    def __init__(self, attempts: list[tuple[str, str]]) -> None:
        super().__init__("all LLM providers failed: " + ", ".join(f"{n}={r}" for n, r in attempts))
        self.attempts = attempts


class LLMRouter:
    def __init__(self, slots: list[ProviderSlot], *, max_wait_s: float = 2.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 chaos: ChaosConfig | None = None) -> None:
        self._slots = slots
        self._max_wait_s = max_wait_s
        self._clock = clock
        self._sleep = sleep
        self._chaos = chaos
        self._cooldown_until: dict[str, float] = {}

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int,
                       json_mode: bool = False, on_token: OnToken | None = None,
                       on_reset: Callable[[], Awaitable[None]] | None = None,
                       purpose: str = "answer") -> LLMResult:
        attempts: list[tuple[str, str]] = []
        estimate = sum(approx_tokens(m.content) for m in messages) + max_tokens

        for slot in self._slots:
            name = slot.provider.name
            if not slot.breaker.allow():
                attempts.append((name, "circuit_open"))
                continue
            if self._cooldown_until.get(name, 0.0) > self._clock():
                attempts.append((name, "cooldown"))
                continue
            if slot.limiter is not None and not slot.limiter.can_afford(estimate):
                wait = slot.limiter.wait_time(estimate)
                if wait <= self._max_wait_s:
                    await self._sleep(wait)
                else:
                    attempts.append((name, "budget"))
                    continue

            emitted = False

            async def _on_token(text: str) -> None:
                nonlocal emitted
                emitted = True
                if on_token is not None:
                    await on_token(text)

            error: LLMError | None = None
            forced = self._chaos.llm_force_error.get(name) if self._chaos else None
            if forced is not None:
                error = LLMError(forced, "forced by chaos panel")
            else:
                try:
                    result = await slot.provider.generate(
                        messages, max_tokens=max_tokens, json_mode=json_mode, on_token=_on_token)
                except LLMError as exc:
                    error = exc
                else:
                    slot.breaker.record_success()
                    if slot.limiter is not None:
                        slot.limiter.record(result.usage.input_tokens + result.usage.output_tokens)
                    return result

            slot.breaker.record_failure()
            if error.kind == "rate_limit":
                self._cooldown_until[name] = self._clock() + (error.retry_after or DEFAULT_COOLDOWN_S)
            attempts.append((name, error.kind))
            if emitted and on_reset is not None:
                await on_reset()

        raise AllProvidersFailed(attempts)

    def price_for(self, provider_name: str) -> ModelPrice:
        for slot in self._slots:
            if slot.provider.name == provider_name:
                return slot.price
        raise KeyError(provider_name)

    def status(self) -> list[dict]:
        out = []
        for slot in self._slots:
            name = slot.provider.name
            until = self._cooldown_until.get(name)
            out.append({
                "name": name,
                "model": slot.provider.model,
                "circuit": slot.breaker.state,
                "cooldown_until": until if until and until > self._clock() else None,
            })
        return out
