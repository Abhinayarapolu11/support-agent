"""The agent state machine end to end with a ScriptedLLM."""
import asyncio
import json

import pytest

from helpers import (REFUND_SENTENCE_1, assert_turn_invariants, first, last_message, step_status,
                     tool_calls, tool_results, trace_of, types)

ALICE = "alice@example.com, card ending in 4242"


def cite(answer: str, needle: str = "14 days"):
    """A scripted LLM reply that cites whichever evidence item contains `needle`."""
    def _reply(msgs):
        payload = json.loads(msgs[-1].content)
        eid = next(e["id"] for e in payload["evidence"] if needle in e["text"])
        return f"{answer} [{eid}]."
    return _reply


# ------------------------------------------------------------------ simple routes + Q&A

async def test_greeting_uses_no_llm(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "Hi there")
    assert_turn_invariants(events)
    assert last_message(events).data["source"] == "template" and h.llm.calls == []
    t = trace_of(events)["totals"]
    assert t["llm_calls"] == 0 and t["code_steps"] >= 1
    state = await h.state(sid)
    assert [m.role for m in state.history] == ["user", "assistant"]
    assert state.history[1].text == last_message(events).data["text"]


async def test_out_of_scope_and_unknown(make_agent):
    h = make_agent(['{"intent": "unknown"}'])
    sid = await h.new_session()
    oos = await h.turn(sid, "write me a poem about cats")
    assert last_message(oos).data["source"] == "template" and "retrieve" not in [
        e.data["name"] for e in oos if e.type == "step"]
    unk = await h.turn(sid, "blorp zzzz")
    msg = last_message(unk).data
    assert msg["source"] == "template" and "Talk to a human" in msg["suggestions"]
    assert len(h.llm.calls) == 1                      # one intent-fallback call only
    assert any(e.type == "step" and e.data["name"] == "classify" and e.data["handled_by"] == "llm" for e in unk)


async def test_policy_question_llm_answer(make_agent):
    h = make_agent([cite("Pro plans can be refunded within 14 days of the invoice date")])
    sid = await h.new_session()
    events = await h.turn(sid, "What is your refund policy for Pro?")
    assert_turn_invariants(events)
    assert step_status(events, "retrieve") == "done" and step_status(events, "generate") == "done"
    assert step_status(events, "verify_answer") == "done"
    assert "token" in types(events)
    msg = last_message(events).data
    assert msg["source"] == "llm" and "[E1]" not in msg["text"] and "14 days" in msg["text"]
    assert msg["citations"][0]["doc_id"] == "refunds-pro" and msg["citations"][0]["eid"].startswith("E")
    assert len(h.llm.calls) == 1
    user_payload = h.llm.calls[0][1].content
    assert REFUND_SENTENCE_1 in user_payload
    assert trace_of(events)["totals"]["llm_calls"] == 1


async def test_unsupported_answer_falls_back_to_evidence(make_agent):
    h = make_agent(["Refunds are available within 60 days [E1]."])
    sid = await h.new_session()
    events = await h.turn(sid, "What is your refund policy?")
    assert step_status(events, "verify_answer") == "failed"
    msg = last_message(events).data
    assert msg["source"] == "fallback" and "14 days" in msg["text"] and "60" not in msg["text"]
    assert "Talk to a human" in msg["suggestions"]


async def test_llm_down_falls_back_gracefully(make_agent):
    from app.llm.base import LLMError

    h = make_agent([LLMError("server_error")])
    sid = await h.new_session()
    events = await h.turn(sid, "What is your refund policy?")
    assert step_status(events, "generate") == "failed"
    assert last_message(events).data["source"] == "fallback"
    assert not any(e.type == "error" and not e.data["recoverable"] for e in events)


async def test_low_confidence_offers_human_without_llm(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "Do you have a policy on the weather?")
    msg = last_message(events).data
    assert msg["source"] == "template" and "Talk to a human" in msg["suggestions"] and h.llm.calls == []


async def test_personal_data_never_reaches_llm(make_agent):
    h = make_agent([cite("Pro plans can be refunded within 14 days")])
    sid = await h.new_session()
    await h.turn(sid, "my email is alice@example.com, card ending in 4242. What is your refund policy?")
    sent = " ".join(m.content for call in h.llm.calls for m in call)
    assert "alice@example.com" not in sent and "4242" not in sent
    assert (await h.state(sid)).slots["email"] == "alice@example.com"


async def test_talk_to_human(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "Let me talk to a human")
    esc = first(events, "escalation").data
    assert esc["ticket_id"].startswith("TCK-") and esc["reason"] == "user_request"
    assert esc["ticket_id"] in last_message(events).data["text"]
    state = await h.state(sid)
    assert state.escalated and state.ticket_id == esc["ticket_id"]


# ------------------------------------------------------------------ auth + account workflows

async def test_refund_happy_path_uses_zero_llm_calls(make_agent):
    from app.agent.state import Confirm

    h = make_agent()
    sid = await h.new_session()
    t1 = await h.turn(sid, "I want a refund for INV-10001")
    assert last_message(t1).data["source"] == "template" and "confirm_request" not in types(t1)
    s1 = await h.state(sid)
    assert s1.active_intent == "refund_request" and s1.slots["invoice_id"] == "INV-10001"

    t2 = await h.turn(sid, ALICE)
    assert_turn_invariants(t2)
    assert tool_calls(t2) == ["verify_identity", "get_subscription", "get_contract", "list_invoices", "fetch_tier_docs"]
    call = first(t2, "tool_call").data
    assert call["args"] == {"email": "[EMAIL]", "card_last4": "[CARD]"}
    cr = first(t2, "confirm_request").data
    assert cr["action"] == "refund" and cr["params"] == {"invoice_id": "INV-10001", "amount_usd": "29.00"}
    s2 = await h.state(sid)
    assert s2.verified_customer_id == "C001" and s2.tier == "pro" and s2.pending_action.action_id == cr["action_id"]

    t3 = await h.turn(sid, "", confirm=Confirm(action_id=cr["action_id"], approve=True))
    assert tool_calls(t3) == ["execute_action"]
    assert "CONF-" in last_message(t3).data["text"]
    assert next(i for i in h.store.get("C001").invoices if i.invoice_id == "INV-10001").refunded
    assert (await h.state(sid)).pending_action is None
    assert h.llm.calls == []


async def test_confirm_by_text_and_reject(make_agent):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, f"I want a refund for INV-10001. {ALICE}")
    no = await h.turn(sid, "no thanks")
    assert "execute_action" not in tool_calls(no) and (await h.state(sid)).pending_action is None
    await h.turn(sid, "refund INV-10001 please")
    yes = await h.turn(sid, "yes please")
    assert tool_calls(yes) == ["execute_action"] and "CONF-" in last_message(yes).data["text"]


async def test_mismatched_confirm_id_clarifies(make_agent):
    from app.agent.state import Confirm

    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, f"I want a refund for INV-10001. {ALICE}")
    events = await h.turn(sid, "", confirm=Confirm(action_id="wrong", approve=True))
    assert "execute_action" not in tool_calls(events)


async def test_refund_asks_which_invoice(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, f"I want a refund. {ALICE}")
    text = last_message(events).data["text"]
    assert "INV-10001" in text and "INV-10002" in text and "confirm_request" not in types(events)
    follow = await h.turn(sid, "INV-10001")
    assert first(follow, "confirm_request").data["params"]["invoice_id"] == "INV-10001"


@pytest.mark.parametrize("text,needle", [
    (f"Refund INV-10002 please. {ALICE}", "14"),                              # outside the window
    ("Please refund INV-40002, dev@example.com, card ending 4444", "past due"),  # past-due account
    ("I want a refund please, grace@example.com, card ending in 7777", "14"),   # only INV-70002 left; too old
])
async def test_refund_denied(make_agent, text, needle):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, text)
    assert "confirm_request" not in types(events) and "escalation" not in types(events)
    assert needle in last_message(events).data["text"].lower()
    assert step_status(events, "policy_check") == "done"


async def test_large_enterprise_refund_needs_approval(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "I need a refund for INV-20001. Email bob@example.com, last 4 digits 1111")
    esc = first(events, "escalation").data
    assert esc["reason"] == "requires_approval" and esc["ticket_id"] in last_message(events).data["text"]
    assert "confirm_request" not in types(events)


async def test_locked_account_escalates(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "What plan am I on? frank@example.com, card ending in 6666")
    assert first(events, "escalation").data["reason"] == "account_locked"
    assert (await h.state(sid)).verified_customer_id is None


async def test_three_failed_verifications_lock_the_session(make_agent):
    h = make_agent()
    sid = await h.new_session()
    for attempt in range(1, 4):
        events = await h.turn(sid, "What plan am I on? alice@example.com, card ending in 0000")
        assert tool_results(events, "verify_identity")[0].data["error"]["code"] == "MISMATCH"
        state = await h.state(sid)
        assert state.verification_failures == attempt and "email" not in state.slots
    assert first(events, "escalation").data["reason"] == "verification_failed" and state.locked
    after = await h.turn(sid, f"What plan am I on? {ALICE}")
    assert "verify_identity" not in tool_calls(after)


async def test_partial_credentials_ask_for_the_rest(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "What plan am I on? my email is alice@example.com")
    assert tool_calls(events) == [] and "card" in last_message(events).data["text"].lower()
    done = await h.turn(sid, "card ending in 4242")
    assert "Pro" in last_message(done).data["text"]


async def test_account_status_and_memory_across_modes(make_agent):
    h = make_agent()
    sid = await h.verified_session()
    events = await h.turn(sid, "What plan am I on?", mode="voice")
    assert "verify_identity" not in tool_calls(events)
    text = last_message(events).data["text"]
    assert "Pro" in text and "active" in text.lower()
    speaks = [e for e in events if e.type == "speak"]
    assert speaks and [e.data["index"] for e in speaks] == list(range(len(speaks)))
    assert types(events).index("speak") > types(events).index("message")
    assert [m.mode for m in (await h.state(sid)).history][-2:] == ["voice", "voice"]


async def test_tool_failure_escalates(make_agent):
    h = make_agent()
    sid = await h.new_session()
    h.chaos.tool_failure_rate["get_contract"] = 1.0
    events = await h.turn(sid, f"What plan am I on? {ALICE}")
    res = tool_results(events, "get_contract")[0].data
    assert res["ok"] is False and res["attempts"] == 2
    assert step_status(events, "account_context") == "failed"
    assert first(events, "escalation").data["reason"] == "tool_failure"
    assert_turn_invariants(events)


@pytest.mark.parametrize("who,text,expect", [
    ("alice@example.com, card ending in 4242", "upgrade me to enterprise", "escalation"),
    ("grace@example.com, card ending in 7777", "downgrade to free", "confirm_request"),
    ("alice@example.com, card ending in 4242", "I need to reset my 2FA", "confirm_request"),
    ("bob@example.com, card ending in 1111", "I need to reset my 2FA", "escalation"),
    ("bob@example.com, card ending in 1111", "Please cancel my subscription", "confirm_request"),
])
async def test_other_workflows(make_agent, who, text, expect):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, f"{text}. {who}")
    assert expect in types(events)
    if expect == "escalation":
        assert first(events, "escalation").data["reason"] == "requires_approval"


async def test_cancel_mentions_notice_and_plan_change_params(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, "Please cancel my subscription. bob@example.com, card ending in 1111")
    assert "30" in first(events, "confirm_request").data["summary"] + last_message(events).data["text"]
    sid2 = await h.new_session()
    pc = await h.turn(sid2, "downgrade to free. grace@example.com, card ending in 7777")
    assert first(pc, "confirm_request").data["params"] == {"target_tier": "free", "effective": "end_of_period"}
    sid3 = await h.new_session()
    ask = await h.turn(sid3, "I want to change my plan. grace@example.com, card ending in 7777")
    assert "confirm_request" not in types(ask) and (await h.state(sid3)).active_intent == "plan_change"


# ------------------------------------------------------------------ two requests + interrupts

async def test_two_requests_use_planner_then_queue(make_agent):
    from app.agent.state import Confirm

    h = make_agent(['{"steps":[{"intent":"refund_request","invoice_id":"INV-10001"},{"intent":"cancel_subscription"}]}'])
    sid = await h.verified_session()
    events = await h.turn(sid, "Refund INV-10001 and then cancel my subscription")
    cr = first(events, "confirm_request").data
    assert cr["action"] == "refund" and len(h.llm.calls) == 1
    assert [s.intent for s in (await h.state(sid)).queue] == ["cancel_subscription"]
    nxt = await h.turn(sid, "", confirm=Confirm(action_id=cr["action_id"], approve=True))
    assert tool_calls(nxt)[0] == "execute_action"
    assert [e.data["action"] for e in nxt if e.type == "confirm_request"] == ["cancel_subscription"]
    assert len([e for e in nxt if e.type == "message"]) >= 2


async def test_planner_failure_uses_rule_order(make_agent):
    from app.llm.base import LLMError

    h = make_agent([LLMError("timeout")])
    sid = await h.verified_session()
    events = await h.turn(sid, "Refund INV-10001 and then cancel my subscription")
    assert first(events, "confirm_request").data["action"] == "refund"
    assert [s.intent for s in (await h.state(sid)).queue] == ["cancel_subscription"]


async def test_interrupt_saves_partial_answer(make_agent):
    h = make_agent(["Pro plans can be refunded within 14 days of the invoice date [E1]."], token_delay_s=0.05)
    sid = await h.new_session()
    seen = []

    async def consume():
        async for ev in h.agent.handle_turn(sid, "What is your refund policy?", mode="voice"):
            seen.append(ev)

    task = asyncio.create_task(consume())
    for _ in range(200):
        await asyncio.sleep(0.01)
        if any(e.type == "token" for e in seen):
            break
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    state = await h.state(sid)
    assert state.history[-1].role == "assistant" and state.history[-1].truncated
    assert state.history[-1].text and "done" not in types(seen)


async def test_unknown_session_raises(make_agent):
    h = make_agent()
    with pytest.raises(KeyError):
        await h.turn("missing", "hi")
