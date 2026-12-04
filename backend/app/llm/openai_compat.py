"""OpenAI-compatible chat provider over raw httpx (Groq, Gemini and OpenRouter all speak this)."""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

import httpx

from app.llm.base import LLMError, LLMMessage, LLMResult, LLMUsage, OnToken
from app.rag.evidence import approx_tokens


def _status_error(status: int, headers: httpx.Headers, body: str) -> LLMError:
    if status == 429:
        retry = headers.get("retry-after")
        try:
            retry_after = float(retry) if retry is not None else None
        except ValueError:
            retry_after = None
        return LLMError("rate_limit", f"rate limited: {body[:200]}", retry_after)
    if status in (401, 403):
        return LLMError("auth", f"auth failed ({status})")
    if status >= 500:
        return LLMError("server_error", f"server error {status}")
    return LLMError("bad_request", f"bad request {status}: {body[:200]}")


_THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)


def strip_reasoning(text: str) -> str:
    """Remove <think>...</think> blocks some reasoning models put in the reply text."""
    return _THINK_RE.sub("", text).strip()


async def _next_line(iterator: Any) -> str | None:
    try:
        return await iterator.__anext__()
    except StopAsyncIteration:
        return None


class OpenAICompatProvider:
    def __init__(self, name: str, base_url: str, api_key: str, model: str, *,
                 first_token_timeout_s: float = 6.0, total_timeout_s: float = 15.0,
                 extra_body: dict | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.name = name
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._first_token_timeout_s = first_token_timeout_s
        self._total_timeout_s = total_timeout_s
        self._extra_body = dict(extra_body or {})
        self._transport = transport

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int,
                       temperature: float = 0.0, json_mode: bool = False,
                       on_token: OnToken | None = None) -> LLMResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        body.update(self._extra_body)

        start = time.perf_counter()
        try:
            return await asyncio.wait_for(self._run(body, messages, on_token, start),
                                          timeout=self._total_timeout_s)
        except asyncio.TimeoutError as exc:
            raise LLMError("timeout", "The model took too long to respond.") from exc

    async def _run(self, body: dict, messages: list[LLMMessage], on_token: OnToken | None,
                   start: float) -> LLMResult:
        url = f"{self._base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        pieces: list[str] = []
        usage: dict | None = None
        first_ms: float | None = None

        try:
            async with httpx.AsyncClient(transport=self._transport,
                                         timeout=httpx.Timeout(self._total_timeout_s)) as client:
                async with client.stream("POST", url, json=body, headers=headers) as resp:
                    if resp.status_code >= 400:
                        raw = (await resp.aread()).decode("utf-8", "replace")
                        raise _status_error(resp.status_code, resp.headers, raw)

                    lines = resp.aiter_lines()
                    while True:
                        if first_ms is None:
                            remaining = self._first_token_timeout_s - (time.perf_counter() - start)
                            if remaining <= 0:
                                raise LLMError("timeout", "No first token in time.")
                            try:
                                line = await asyncio.wait_for(_next_line(lines), timeout=remaining)
                            except asyncio.TimeoutError as exc:
                                raise LLMError("timeout", "No first token in time.") from exc
                        else:
                            line = await _next_line(lines)
                        if line is None:
                            break
                        if not line.startswith("data:"):
                            continue
                        payload = line[len("data:"):].strip()
                        if payload == "[DONE]":
                            break
                        chunk = json.loads(payload)
                        found = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage")
                        if found:
                            usage = found
                        choices = chunk.get("choices") or []
                        content = (choices[0].get("delta") or {}).get("content") if choices else None
                        if content:
                            if first_ms is None:
                                first_ms = (time.perf_counter() - start) * 1000
                            pieces.append(content)
                            if on_token is not None:
                                await on_token(content)
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("timeout", str(exc)) from exc
        except httpx.HTTPError as exc:
            raise LLMError("server_error", str(exc)) from exc

        text = strip_reasoning("".join(pieces))
        if usage is not None:
            details = usage.get("prompt_tokens_details") or {}
            result_usage = LLMUsage(
                input_tokens=int(usage.get("prompt_tokens", 0)),
                output_tokens=int(usage.get("completion_tokens", 0)),
                cached_tokens=int(details.get("cached_tokens", 0) or 0),
                estimated=False,
            )
        else:
            result_usage = LLMUsage(
                input_tokens=sum(approx_tokens(m.content) for m in messages),
                output_tokens=approx_tokens(text),
                cached_tokens=0,
                estimated=True,
            )
        return LLMResult(text=text, usage=result_usage, provider=self.name, model=self.model,
                         latency_ms=(time.perf_counter() - start) * 1000, first_token_ms=first_ms)
