"""Light end-to-end eval (cases in data/eval/conversations.yaml).

Offline (default): replays recorded LLM replies from data/eval/recordings/<id>.json. A conversation
with no recording can still pass if it never calls the LLM; otherwise it fails with a clear reason.
Live (--live): calls the real providers from .env keys, and records every LLM reply.

Usage (from backend/):  python -m evals.run_conversations [--live]
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import yaml

from app.agent.state import Confirm
from app.config import REPO_ROOT, Settings, get_settings
from app.llm.base import LLMError, LLMMessage, LLMResult, OnToken
from app.llm.fake import ScriptedLLM
from app.llm.pricing import ModelPrice
from app.llm.providers import build_router
from app.llm.router import AllProvidersFailed, LLMRouter
from app.main import create_app

RECORDINGS = REPO_ROOT / "data" / "eval" / "recordings"


class EvalLLM:
    """Stands in for LLMRouter: records live replies, or replays them offline."""

    name = "eval"
    model = "eval"

    def __init__(self, live_router: LLMRouter | None) -> None:
        self._live = live_router
        self._replay: ScriptedLLM | None = None
        self.recorded: list[str] = []
        self.missing_hit = False
        self._has_recording = True

    def begin(self, texts: list[str] | None) -> None:
        self.recorded = []
        self.missing_hit = False
        self._has_recording = texts is not None
        self._replay = ScriptedLLM(texts or [], name="recorded", model="recorded-1")

    async def generate(self, messages: list[LLMMessage], *, max_tokens: int, json_mode: bool = False,
                       on_token: OnToken | None = None, on_reset: Any = None,
                       purpose: str = "answer") -> LLMResult:
        if self._live is not None:
            result = await self._live.generate(messages, max_tokens=max_tokens, json_mode=json_mode,
                                               on_token=on_token, on_reset=on_reset, purpose=purpose)
            self.recorded.append(result.text)
            return result
        if not self._has_recording:
            self.missing_hit = True
            raise AllProvidersFailed([("recorded", "no_recording")])
        assert self._replay is not None
        try:
            return await self._replay.generate(messages, max_tokens=max_tokens, json_mode=json_mode,
                                               on_token=on_token)
        except LLMError as exc:
            raise AllProvidersFailed([("recorded", exc.kind)]) from exc

    def price_for(self, provider_name: str) -> ModelPrice:
        return ModelPrice(0.0, 0.0, True)

    def status(self) -> list[dict]:
        return [{"name": "eval", "model": "eval", "circuit": "closed", "cooldown_until": None}]


def _check_turn(spec: dict, events: list, last_text: str, last_source: str | None,
                tools_called: list[str], eval_llm: EvalLLM) -> list[str]:
    failures: list[str] = []
    types = [e.type for e in events]
    for wanted in spec.get("events", []):
        if wanted not in types:
            failures.append(f"missing event {wanted}")
    for banned in spec.get("no_events", []):
        if banned in types:
            failures.append(f"unexpected event {banned}")
    if "source" in spec and last_source != spec["source"]:
        failures.append(f"source {last_source!r} != {spec['source']!r}")
    for text in spec.get("contains", []):
        if text.lower() not in last_text.lower():
            failures.append(f"message lacks {text!r}")
    for text in spec.get("not_contains", []):
        if text.lower() in last_text.lower():
            failures.append(f"message contains {text!r}")
    for tool in spec.get("tools", []):
        if tool not in tools_called:
            failures.append(f"tool {tool} not called")
    if "max_llm_calls" in spec:
        calls = next((e.data["totals"]["llm_calls"] for e in events if e.type == "trace"), 0)
        if calls > spec["max_llm_calls"]:
            failures.append(f"llm calls {calls} > {spec['max_llm_calls']}")
    if eval_llm.missing_hit:
        failures.append("no recorded LLM reply for this conversation (run once with --live)")
    return failures


async def _run_conversation(ctx: Any, eval_llm: EvalLLM, conv: dict, live: bool) -> dict:
    recording_path = RECORDINGS / f"{conv['id']}.json"
    texts = None
    if not live and recording_path.exists():
        texts = json.loads(recording_path.read_text(encoding="utf-8"))
    eval_llm.begin(texts)

    session = await ctx.sessions.create()
    failures: list[str] = []
    for index, turn in enumerate(conv["turns"], start=1):
        text = turn.get("user", "")
        confirm = None
        if text == "":
            state = await ctx.sessions.get(session.session_id)
            if state is not None and state.pending_action is not None:
                confirm = Confirm(action_id=state.pending_action.action_id, approve=True)
        events = [e async for e in ctx.agent.handle_turn(session.session_id, text, mode="chat",
                                                         confirm=confirm)]
        messages = [e for e in events if e.type == "message"]
        last = messages[-1].data if messages else {"text": "", "source": None}
        tools_called = [e.data["tool"] for e in events if e.type == "tool_call"]
        turn_failures = _check_turn(turn, events, last["text"], last["source"], tools_called, eval_llm)
        failures.extend(f"turn {index}: {f}" for f in turn_failures)

    if live:
        RECORDINGS.mkdir(parents=True, exist_ok=True)
        recording_path.write_text(json.dumps(eval_llm.recorded, indent=2), encoding="utf-8")
    return {"id": conv["id"], "passed": not failures, "failures": failures}


async def run_all(path: Path, live: bool) -> list[dict]:
    settings: Settings = get_settings().model_copy(update={"database_url": None})   # fresh demo data
    if live:
        live_settings = settings.model_copy(update={"llm_mode": "live"})
        live_router = build_router(live_settings)
        eval_llm = EvalLLM(live_router)
    else:
        eval_llm = EvalLLM(None)
    app = create_app(settings, llm=eval_llm)
    ctx = app.state.context

    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    report: list[dict] = []
    for conv in spec["conversations"]:
        report.append(await _run_conversation(ctx, eval_llm, conv, live))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the light conversation eval.")
    parser.add_argument("--live", action="store_true", help="call real LLM providers and record replies")
    args = parser.parse_args()
    report = asyncio.run(run_all(REPO_ROOT / "data" / "eval" / "conversations.yaml", live=args.live))
    width = max(len(r["id"]) for r in report)
    for row in report:
        status = "PASS" if row["passed"] else "FAIL"
        print(f"{status}  {row['id']:<{width}}")
        for failure in row["failures"]:
            print(f"      - {failure}")
    passed = sum(1 for r in report if r["passed"])
    print(f"\n{passed}/{len(report)} conversations passed")


if __name__ == "__main__":
    main()
