"""Shared test helpers."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"


class FakeClock:
    """Manually advanced clock for rate limiters, breakers and tracers."""

    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make_chunk(doc_id: str, text: str, *, title: str | None = None, tier: str = "all",
               idx: int = 0, topic: str = "topic"):
    from app.rag.chunker import Chunk

    return Chunk(chunk_id=f"{doc_id}#{idx}", doc_id=doc_id, title=title or doc_id, tier=tier,
                 topic=topic, heading=title or doc_id, text=text)


def scored(chunk, vector_score: float, bm25_score: float = 1.0, rank: int = 1):
    from app.rag.retriever import ScoredChunk

    return ScoredChunk(chunk=chunk, score=1.0 / (60 + rank), vector_score=vector_score,
                       bm25_score=bm25_score, rank=rank)


class FakeRetriever:
    """Returns canned results: the first keyword found in the query wins."""

    def __init__(self, by_keyword: dict[str, list] | None = None, default: list | None = None):
        self.by_keyword = by_keyword or {}
        self.default = default or []
        self.calls: list[tuple[str, int, str | None]] = []

    def search(self, query: str, k: int = 3, tier: str | None = None):
        self.calls.append((query, k, tier))
        q = query.lower()
        for keyword, results in self.by_keyword.items():
            if keyword in q:
                return list(results[:k])
        return list(self.default[:k])


REFUND_SENTENCE_1 = "Pro customers can request a refund within 14 days of the invoice date."
REFUND_SENTENCE_2 = "Requests after 14 days cannot be refunded."
CANCEL_SENTENCE = ("Free and Pro subscriptions can be cancelled at any time. "
                   "Cancellation takes effect at the end of the current billing period.")


def default_fake_retriever() -> FakeRetriever:
    refund = make_chunk("refunds-pro", f"## Refund window\n{REFUND_SENTENCE_1} {REFUND_SENTENCE_2}",
                        title="Refunds on the Pro plan", tier="pro", topic="refunds")
    cancel = make_chunk("cancellation", f"## Free and Pro\n{CANCEL_SENTENCE}",
                        title="Cancelling your subscription", topic="cancellation")
    plans = make_chunk("plan-changes", "## Upgrades\nUpgrades take effect immediately and the price "
                       "difference is prorated.", title="Upgrading and downgrading", topic="plans")
    twofa = make_chunk("2fa-reset", "## Free and Pro\nFree and Pro users can reset two-factor "
                       "authentication through support after verifying their identity.",
                       title="Resetting two-factor authentication", topic="security")
    weather = make_chunk("sla-support", "## Hours\nOur support team works Monday to Friday.",
                         title="Support response times and uptime", topic="support")
    return FakeRetriever(
        by_keyword={
            "refund": [scored(refund, 0.9, 3.0, 1)],
            "cancel": [scored(cancel, 0.9, 3.0, 1)],
            "plan": [scored(plans, 0.9, 3.0, 1)],
            "2fa": [scored(twofa, 0.9, 3.0, 1)],
            "weather": [scored(weather, 0.1, 0.0, 1)],
        },
        default=[],
    )


# ---------------------------------------------------------------- event helpers

def types(events) -> list[str]:
    return [e.type for e in events]


def messages(events) -> list:
    return [e for e in events if e.type == "message"]


def last_message(events):
    found = messages(events)
    assert found, f"no message event in {types(events)}"
    return found[-1]


def tool_calls(events) -> list[str]:
    return [e.data["tool"] for e in events if e.type == "tool_call"]


def tool_results(events, tool: str) -> list:
    return [e for e in events if e.type == "tool_result" and e.data["tool"] == tool]


def step_status(events, name: str) -> str | None:
    status = None
    for e in events:
        if e.type == "step" and e.data["name"] == name:
            status = e.data["status"]
    return status


def first(events, type_: str):
    found = [e for e in events if e.type == type_]
    assert found, f"no {type_} event in {types(events)}"
    return found[0]


def trace_of(events) -> dict:
    return first(events, "trace").data


def assert_turn_invariants(events) -> None:
    t = types(events)
    assert t[0] == "turn_started", t
    assert t[-1] == "done", t
    assert t[-2] == "trace", t
    assert [e.seq for e in events] == list(range(len(events)))
    assert len({e.turn_id for e in events}) == 1


def parse_sse(body: str) -> list[dict]:
    out = []
    for block in body.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        assert lines[0].startswith("event: "), block
        data_line = next(line for line in lines if line.startswith("data: "))
        payload = json.loads(data_line[len("data: "):])
        assert payload["type"] == lines[0][len("event: "):]
        out.append(payload)
    return out


@dataclass
class Harness:
    agent: Any
    sessions: Any
    store: Any
    llm: Any
    chaos: Any
    retriever: Any
    runner: Any
    settings: Any
    extra: dict = field(default_factory=dict)

    async def new_session(self) -> str:
        state = await self.sessions.create()
        return state.session_id

    async def turn(self, session_id: str, text: str, *, mode: str = "chat", confirm=None) -> list:
        events = []
        async for ev in self.agent.handle_turn(session_id, text, mode=mode, confirm=confirm):
            events.append(ev)
        return events

    async def state(self, session_id: str):
        return await self.sessions.get(session_id)

    async def verified_session(self, email: str = "alice@example.com", last4: str = "4242") -> str:
        """A session where the customer is already verified (via an account_status turn)."""
        sid = await self.new_session()
        events = await self.turn(sid, f"What plan am I on? {email}, card ending in {last4}")
        state = await self.state(sid)
        assert state.verified_customer_id is not None, types(events)
        return sid
