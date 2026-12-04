"""LLM provider interface and shared types."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable, Literal, Protocol

OnToken = Callable[[str], Awaitable[None]]


@dataclass
class LLMMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass
class LLMUsage:
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    estimated: bool = False


@dataclass
class LLMResult:
    text: str
    usage: LLMUsage
    provider: str
    model: str
    latency_ms: float
    first_token_ms: float | None = None


class LLMError(Exception):
    def __init__(self, kind: Literal["timeout", "rate_limit", "server_error", "bad_request", "auth"],
                 message: str = "", retry_after: float | None = None) -> None:
        super().__init__(message or kind)
        self.kind = kind
        self.retry_after = retry_after


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int,
                       temperature: float = 0.0, json_mode: bool = False,
                       on_token: OnToken | None = None) -> LLMResult: ...
