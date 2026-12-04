"""Config, events, prompts, verify, templates, session store, tracer."""
import json
from datetime import date

import pytest
from pydantic import ValidationError

from helpers import FakeClock


# ------------------------------------------------------------------ config + events

def test_settings(monkeypatch):
    from app.config import REPO_ROOT, Settings

    s = Settings(_env_file=None)
    assert s.llm_mode == "fake" and s.demo_today == date(2026, 12, 1)
    assert s.data_dir == REPO_ROOT / "data" and (s.data_dir / "policies.yaml").exists()
    assert (s.retrieval_k, s.max_verification_attempts, s.database_url) == (5, 3, None)
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("TOOL_TIMEOUT_S", "1.5")
    s2 = Settings(_env_file=None)
    assert (s2.llm_mode, s2.tool_timeout_s) == ("live", 1.5)


def test_events():
    from app.events import Event, EventEmitter, sse_encode

    em = EventEmitter("t1", clock=lambda: 1000.0)
    a = em.emit("turn_started", session_id="s", mode="chat")
    b = em.emit("done", interrupted=False)
    assert (a.seq, b.seq, a.ts, a.turn_id) == (0, 1, 1_000_000.0, "t1")
    assert a.data == {"session_id": "s", "mode": "chat"}
    with pytest.raises(ValidationError):
        Event(type="nope", turn_id="t", seq=0, ts=0, data={})
    ev = Event(type="token", turn_id="t", seq=3, ts=1.0, data={"text": "hi"})
    s = sse_encode(ev)
    assert s.startswith("event: token\ndata: ") and s.endswith("\n\n")
    assert json.loads(s.split("data: ", 1)[1]) == ev.model_dump()


# ------------------------------------------------------------------ prompts

def ev(n=1, text="Pro customers can request a refund within 14 days of the invoice date."):
    from app.rag.evidence import EvidenceItem

    return [EvidenceItem(f"E{i}", f"refunds-pro#{i}", "refunds-pro", "Refunds on the Pro plan", text)
            for i in range(1, n + 1)]


def test_answer_messages():
    from app.llm.prompts import ANSWER_SYSTEM, build_answer_messages
    from app.rag.evidence import approx_tokens

    msgs = build_answer_messages("What is the refund window?", "pro", ev(2), [("user", "hi"), ("assistant", "Hello!")])
    assert [m.role for m in msgs] == ["system", "user"] and msgs[0].content == ANSWER_SYSTEM
    p = json.loads(msgs[1].content)
    assert p["question"] == "What is the refund window?" and p["tier"] == "pro"
    assert [e["id"] for e in p["evidence"]] == ["E1", "E2"]
    assert p["recent"] == [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "Hello!"}]
    other = build_answer_messages("x", None, ev(1, "y"), [])
    assert other[0].content == msgs[0].content                       # byte-identical system prompt
    assert "INSUFFICIENT" in ANSWER_SYSTEM and "[E1]" in ANSWER_SYSTEM
    big = build_answer_messages("How long do refunds take on Pro?", "pro", ev(6, " ".join(["word"] * 25) + "."), [])
    assert sum(approx_tokens(m.content) for m in big) <= 900


def test_intent_and_planner_prompts():
    from app.llm.prompts import (INTENT_SYSTEM, PLANNER_SYSTEM, build_intent_messages,
                                 build_planner_messages, parse_intent, parse_plan)

    im = build_intent_messages("hmm", ["a", "b"])
    assert im[0].content == INTENT_SYSTEM and json.loads(im[1].content) == {"message": "hmm", "intents": ["a", "b"]}
    pm = build_planner_messages("x", ["refund_request"])
    assert pm[0].content == PLANNER_SYSTEM and json.loads(pm[1].content) == {"message": "x", "action_intents": ["refund_request"]}
    allowed = ["refund_request", "cancel_subscription"]
    assert parse_intent('{"intent": "refund_request"}', allowed) == "refund_request"
    assert parse_intent('```json\n{"intent": "cancel_subscription"}\n```', allowed) == "cancel_subscription"
    assert parse_intent('{"intent": "hack"}', allowed) == "unknown"
    assert parse_intent("not json", allowed) == "unknown"
    plan = parse_plan('{"steps":[{"intent":"refund_request","invoice_id":"INV-10001"},{"intent":"bogus"},'
                      '{"intent":"cancel_subscription"}]}', allowed)
    assert plan == [{"intent": "refund_request", "invoice_id": "INV-10001"}, {"intent": "cancel_subscription"}]
    assert len(parse_plan(json.dumps({"steps": [{"intent": "refund_request"}] * 5}), allowed)) == 3
    assert parse_plan("nope", allowed) == [] and parse_plan('{"steps": "x"}', allowed) == []


# ------------------------------------------------------------------ verify

@pytest.mark.parametrize("answer,reason", [
    ("Refunds are available within 60 days [E1].", "unsupported_number:60"),
    ("Refunds are available within 14 days.", "no_citation"),
    ("Refunds are available within 14 days [E9].", "unknown_citation:E9"),
    ("", "empty"),
    ("INSUFFICIENT", "insufficient"),
    (" ".join(["word"] * 130) + " [E1]", "too_long"),
    ("We guarantee a refund within 14 days [E1].", "banned_phrase:guarantee"),
])
def test_verify_failures(answer, reason):
    from app.agent.verify import verify_answer

    v = verify_answer(answer, ev(1))
    assert not v.ok and reason in v.reasons


def test_verify_ok_and_facts():
    from app.agent.verify import verify_answer

    v = verify_answer("Pro plans can be refunded within 14 days [E1].", ev(1))
    assert v.ok and v.reasons == [] and v.cited == ["E1"]
    assert v.clean_text == "Pro plans can be refunded within 14 days."
    assert verify_answer("A [E2] B [E1] C [E2] 14", ev(2)).cited == ["E2", "E1"]
    assert not verify_answer("Your refund of 29 dollars is fine [E1].", ev(1)).ok
    assert verify_answer("Your refund of 29 dollars is fine [E1].", ev(1), facts={"amount": "29.00"}).ok
    pct = ev(1, "Pro includes a 99.5% monthly uptime commitment.")
    assert verify_answer("Pro has 99.5% uptime [E1].", pct).ok


# ------------------------------------------------------------------ templates

REQUIRED = {
    "greeting": set(), "thanks": set(), "goodbye": set(), "clarify": set(), "out_of_scope": {"company"},
    "ask_verification": set(), "ask_email": set(), "ask_card_last4": set(),
    "verify_failed": {"attempts_left"}, "verify_locked": set(), "verified": {"name"},
    "account_status": {"name", "tier", "contract_status", "renewal_date"}, "ask_invoice": {"invoices"},
    "refund_confirm": {"invoice_id", "amount"}, "cancel_confirm": {"notice"},
    "plan_change_ask_target": set(), "plan_change_confirm": {"target", "effective"},
    "reset_2fa_confirm": set(), "denied": {"reason"}, "needs_approval": {"reason", "ticket_id"},
    "action_done": {"summary", "confirmation_id"}, "action_cancelled": set(), "low_confidence": set(),
    "escalated": {"ticket_id"}, "tool_failed": {"ticket_id"}, "llm_fallback_answer": {"evidence"},
    "next_step": {"intent_label"},
}


def test_templates():
    from app.agent.templates import TEMPLATE_FIELDS, TEMPLATES, render

    assert set(REQUIRED) <= set(TEMPLATES)
    for tid, fields in REQUIRED.items():
        assert TEMPLATE_FIELDS[tid] == fields, tid
        text = render(tid, **{f: f"<{f}>" for f in fields})
        assert text.strip() and all(f"<{f}>" in text for f in fields), tid
    with pytest.raises(KeyError):
        render("action_done", summary="x")
    assert "NimbusDesk" in render("out_of_scope", company="NimbusDesk")


# ------------------------------------------------------------------ session store + tracer

async def test_in_memory_session_store():
    from app.agent.state import Message
    from app.session.store import InMemorySessionStore

    store = InMemorySessionStore()
    s = await store.create()
    assert s.session_id and s.created_at > 0 and s.history == []
    got = await store.get(s.session_id)
    got.history.append(Message(role="user", text="hi", mode="chat", ts=1.0))
    assert (await store.get(s.session_id)).history == []                 # copies, not shared
    await store.save(got)
    assert (await store.get(s.session_id)).history[0].text == "hi"
    assert await store.get("missing") is None
    await store.append_trace(s.session_id, {"n": 1})
    await store.append_trace(s.session_id, {"n": 2})
    assert await store.list_traces(s.session_id) == [{"n": 1}, {"n": 2}]


def test_tracer():
    from app.llm.base import LLMMessage, LLMResult, LLMUsage
    from app.llm.pricing import ModelPrice
    from app.obs.trace import Tracer

    clk = FakeClock()
    tr = Tracer("t1", "s1", mode="voice", clock=clk)
    with tr.span("classify", "code") as sp:
        clk.advance(0.010)
        sp.meta["intent"] = "refund_request"
    with tr.span("get_contract", "tool"):
        clk.advance(0.005)
    with pytest.raises(RuntimeError):
        with tr.span("retrieve", "retrieval"):
            raise RuntimeError("x")
    clk.advance(0.2)
    res = LLMResult(text="ok", usage=LLMUsage(1000, 200, 100), provider="p", model="m", latency_ms=120.0)
    llm_span = tr.add_llm("answer", res, ModelPrice(0.1, 0.5, True), prompt=[LLMMessage("user", "q")])
    assert llm_span.end_ms - llm_span.start_ms == pytest.approx(120.0)
    tr.add_llm_failure("intent", [("p", "timeout")])
    d = tr.to_dict()
    assert (d["turn_id"], d["session_id"], d["mode"]) == ("t1", "s1", "voice")
    spans = {s["name"]: s for s in d["spans"]}
    assert spans["classify"]["latency_ms"] == pytest.approx(10.0) and spans["classify"]["meta"]["intent"] == "refund_request"
    assert spans["retrieve"]["status"] == "error" and spans["intent"]["status"] == "error"
    m = spans["answer"]["meta"]
    assert (m["provider"], m["model"], m["purpose"], m["input_tokens"], m["output_tokens"], m["cached_tokens"]) == \
        ("p", "m", "answer", 1000, 200, 100)
    assert m["prompt"] == [{"role": "user", "content": "q"}] and m["response"] == "ok"
    t = d["totals"]
    assert (t["llm_calls"], t["llm_steps"], t["tool_calls"], t["code_steps"]) == (1, 2, 1, 2)
    assert (t["input_tokens"], t["output_tokens"], t["cached_tokens"]) == (1000, 200, 100)
    assert t["cost_usd_est"] == pytest.approx(0.0002) and t["cost_usd_actual"] == 0.0
    assert t["latency_ms"] == pytest.approx(215.0)
