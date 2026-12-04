"""Tool registry: validation, chaos, timeouts and one retry for read-only tools."""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any

from app.policy.engine import PolicyEngine
from app.tools.chaos import ChaosConfig
from app.tools.impl import IMPLS, ToolFailure
from app.tools.store import CustomerStore

TOOL_NAMES = ("verify_identity", "get_subscription", "get_contract", "list_invoices",
              "fetch_tier_docs", "execute_action", "create_ticket", "get_service_status",
              "schedule_callback", "update_ticket")
READ_ONLY_TOOLS = frozenset({"verify_identity", "get_subscription", "get_contract",
                             "list_invoices", "fetch_tier_docs", "get_service_status"})

# name -> {arg: accepted types}
REQUIRED_ARGS: dict[str, dict[str, tuple[type, ...]]] = {
    "verify_identity": {"email": (str,), "card_last4": (str,)},
    "get_subscription": {"customer_id": (str,)},
    "get_contract": {"customer_id": (str,)},
    "list_invoices": {"customer_id": (str,)},
    "fetch_tier_docs": {"tier": (str,), "query": (str,)},
    "execute_action": {"action": (str,), "customer_id": (str,), "params": (dict,),
                       "idempotency_key": (str,)},
    "create_ticket": {"customer_id": (str, type(None)), "reason": (str,), "summary": (str,)},
    "update_ticket": {"ticket_id": (str,), "note": (str,)},
    "get_service_status": {},
    "schedule_callback": {"customer_id": (str,), "slot_label": (str,), "idempotency_key": (str,)},
}
OPTIONAL_ARGS: dict[str, dict[str, tuple[type, ...]]] = {
    "fetch_tier_docs": {"k": (int,)},
    "create_ticket": {"priority": (str,)},
}


@dataclass
class ToolError:
    code: str
    message: str
    retryable: bool


@dataclass
class ToolResult:
    ok: bool
    data: dict | None = None
    error: ToolError | None = None
    latency_ms: float = 0.0
    attempts: int = 1


@dataclass
class ToolContext:
    store: CustomerStore
    retriever: Any
    engine: PolicyEngine
    chaos: ChaosConfig
    rng: random.Random
    timeout_s: float = 3.0
    status: dict = field(default_factory=dict)      # data/status.yaml, for get_service_status


def _validate(name: str, args: dict) -> str | None:
    for arg, types in REQUIRED_ARGS[name].items():
        if arg not in args:
            return f"missing argument {arg}"
        if not isinstance(args[arg], types):
            return f"{arg} has the wrong type"
    for arg, types in OPTIONAL_ARGS.get(name, {}).items():
        if arg in args and not isinstance(args[arg], types):
            return f"{arg} has the wrong type"
    return None


class ToolRunner:
    def __init__(self, ctx: ToolContext) -> None:
        self.ctx = ctx
        self._idem: dict[str, dict] = {}

    async def run(self, name: str, args: dict) -> ToolResult:
        if name not in REQUIRED_ARGS:
            return ToolResult(ok=False, error=ToolError("UNKNOWN_TOOL", f"Unknown tool {name}", False))
        problem = _validate(name, args)
        if problem:
            return ToolResult(ok=False, error=ToolError("INVALID_ARGS", problem, False))

        start = time.perf_counter()
        max_attempts = 2 if name in READ_ONLY_TOOLS else 1
        attempts = 0
        result: ToolResult | None = None
        while attempts < max_attempts:
            attempts += 1
            result = await self._attempt(name, args)
            if result.ok or not result.error or not result.error.retryable:
                break
        assert result is not None
        result.attempts = attempts
        result.latency_ms = (time.perf_counter() - start) * 1000
        return result

    async def _attempt(self, name: str, args: dict) -> ToolResult:
        try:
            return await asyncio.wait_for(self._execute(name, args), timeout=self.ctx.timeout_s)
        except asyncio.TimeoutError:
            return ToolResult(ok=False, error=ToolError("TIMEOUT", "The service took too long.", True))
        except ToolFailure as exc:
            return ToolResult(ok=False, error=ToolError(exc.code, exc.message, exc.retryable))

    async def _execute(self, name: str, args: dict) -> ToolResult:
        chaos = self.ctx.chaos
        latency = chaos.tool_latency_ms.get(name, 0)
        if latency:
            await asyncio.sleep(latency / 1000)
        if self.ctx.rng.random() < chaos.tool_timeout_rate.get(name, 0.0):
            await asyncio.sleep(self.ctx.timeout_s * 2)
        if self.ctx.rng.random() < chaos.tool_failure_rate.get(name, 0.0):
            raise ToolFailure("UPSTREAM_ERROR", "The service failed. Please try again.", True)
        data = IMPLS[name](self.ctx, args, self._idem)
        return ToolResult(ok=True, data=data)
