"""Customer store, tools, chaos, ToolRunner."""
import time

import pytest

from helpers import FakeRetriever, make_chunk, scored


async def test_verify_identity(make_runner):
    r = make_runner()
    ok = await r.run("verify_identity", {"email": "ALICE@example.com", "card_last4": "4242"})
    assert ok.ok and ok.data == {"customer_id": "C001", "name": "Alice Martin"} and ok.attempts == 1
    bad = await r.run("verify_identity", {"email": "alice@example.com", "card_last4": "0000"})
    missing = await r.run("verify_identity", {"email": "nobody@example.com", "card_last4": "0000"})
    assert (bad.error.code, missing.error.code) == ("MISMATCH", "NOT_FOUND")
    assert bad.error.message == missing.error.message == "We couldn't verify those details."
    locked = await r.run("verify_identity", {"email": "frank@example.com", "card_last4": "6666"})
    assert locked.error.code == "LOCKED"


async def test_bad_calls(make_runner):
    r = make_runner()
    res = await r.run("verify_identity", {"email": "alice@example.com"})
    assert (res.ok, res.error.code, res.error.retryable, res.attempts) == (False, "INVALID_ARGS", False, 1)
    assert (await r.run("drop_tables", {})).error.code == "UNKNOWN_TOOL"
    assert (await r.run("get_subscription", {"customer_id": "C999"})).error.code == "NOT_FOUND"


async def test_account_tools(make_runner):
    r = make_runner()
    sub = (await r.run("get_subscription", {"customer_id": "C001"})).data
    assert sub == {"tier": "pro", "seats": 8, "billing_status": "ok", "price_usd_month": 29}
    assert (await r.run("get_subscription", {"customer_id": "C002"})).data["price_usd_month"] is None
    con = (await r.run("get_contract", {"customer_id": "C005"})).data
    assert con["status"] == "expired" and con["renewal_date"] is None and con["notice_days"] == 0
    assert con["start_date"] == "2025-10-01" and con["cancel_at_period_end"] is False
    assert (await r.run("get_contract", {"customer_id": "C002"})).data["notice_days"] == 30
    invs = (await r.run("list_invoices", {"customer_id": "C001"})).data["invoices"]
    assert [i["invoice_id"] for i in invs] == ["INV-10001", "INV-10002"]
    assert invs[0] == {"invoice_id": "INV-10001", "amount_usd": "29.00", "date": "2026-11-25",
                       "status": "paid", "refunded": False}


async def test_fetch_tier_docs(make_runner):
    fr = FakeRetriever(default=[scored(make_chunk("refunds-pro", "Refund text.", tier="pro"), 0.9, 2.0)])
    r = make_runner(retriever=fr)
    res = await r.run("fetch_tier_docs", {"tier": "pro", "query": "refunds pro", "k": 1})
    assert res.ok and fr.calls == [("refunds pro", 1, "pro")]
    c = res.data["chunks"][0]
    assert {k: c[k] for k in ("chunk_id", "doc_id", "tier", "text")} == {
        "chunk_id": "refunds-pro#0", "doc_id": "refunds-pro", "tier": "pro", "text": "Refund text."}
    assert "title" in c and "score" in c


async def test_execute_refund_idempotent(make_runner, store):
    r = make_runner()
    args = {"action": "refund", "customer_id": "C001", "params": {"invoice_id": "INV-10001"},
            "idempotency_key": "s1:a1"}
    first = await r.run("execute_action", args)
    assert first.ok and first.data["confirmation_id"].startswith("CONF-")
    assert len(first.data["confirmation_id"]) == 13 and first.data["replayed"] is False
    assert first.data["status"] == "completed" and first.data["action"] == "refund"
    assert next(i for i in store.get("C001").invoices if i.invoice_id == "INV-10001").refunded
    again = await r.run("execute_action", args)  # invoice now refunded, but the same key replays
    assert again.ok and again.data["replayed"] is True
    assert again.data["confirmation_id"] == first.data["confirmation_id"]


async def test_execute_rechecks_policy(make_runner, store):
    r = make_runner()
    late = await r.run("execute_action", {"action": "refund", "customer_id": "C001",
                                          "params": {"invoice_id": "INV-10002"}, "idempotency_key": "k2"})
    assert late.error.code == "NOT_ALLOWED"
    assert not next(i for i in store.get("C001").invoices if i.invoice_id == "INV-10002").refunded
    ent2fa = await r.run("execute_action", {"action": "reset_2fa", "customer_id": "C002", "params": {},
                                            "idempotency_key": "k3"})
    assert ent2fa.error.code == "NOT_ALLOWED"
    weird = await r.run("execute_action", {"action": "delete_account", "customer_id": "C001",
                                           "params": {}, "idempotency_key": "k4"})
    assert weird.error.code == "NOT_ALLOWED"


async def test_execute_side_effects(make_runner, store):
    r = make_runner()
    assert (await r.run("execute_action", {"action": "change_plan", "customer_id": "C001",
                                           "params": {"target_tier": "free"}, "idempotency_key": "k5"})).ok
    assert store.get("C001").tier == "free"
    assert (await r.run("execute_action", {"action": "cancel_subscription", "customer_id": "C007",
                                           "params": {}, "idempotency_key": "k6"})).ok
    assert store.get("C007").contract.cancel_at_period_end is True
    assert (await r.run("execute_action", {"action": "reset_2fa", "customer_id": "C007",
                                           "params": {}, "idempotency_key": "k7"})).ok


async def test_create_ticket(make_runner, store):
    r = make_runner()
    a = await r.run("create_ticket", {"customer_id": "C001", "reason": "user_request", "summary": "help"})
    b = await r.run("create_ticket", {"customer_id": None, "reason": "tool_failure", "summary": "x",
                                      "priority": "high"})
    assert (a.data["ticket_id"], b.data["ticket_id"]) == ("TCK-0001", "TCK-0002")
    assert len(store.tickets) == 2 and store.tickets[1].priority == "high"


async def test_chaos_failure_retries_read_only_once(make_runner):
    from app.tools.chaos import ChaosConfig

    r = make_runner(chaos=ChaosConfig(tool_failure_rate={"get_subscription": 1.0}))
    res = await r.run("get_subscription", {"customer_id": "C001"})
    assert (res.ok, res.error.code, res.error.retryable, res.attempts) == (False, "UPSTREAM_ERROR", True, 2)


async def test_chaos_failure_never_retries_actions(make_runner, store):
    from app.tools.chaos import ChaosConfig

    r = make_runner(chaos=ChaosConfig(tool_failure_rate={"execute_action": 1.0}))
    res = await r.run("execute_action", {"action": "refund", "customer_id": "C001",
                                         "params": {"invoice_id": "INV-10001"}, "idempotency_key": "k8"})
    assert (res.ok, res.attempts) == (False, 1)
    assert not next(i for i in store.get("C001").invoices if i.invoice_id == "INV-10001").refunded


async def test_chaos_timeout_and_latency(make_runner):
    from app.tools.chaos import ChaosConfig

    r = make_runner(chaos=ChaosConfig(tool_timeout_rate={"get_contract": 1.0},
                                      tool_latency_ms={"list_invoices": 30}), timeout_s=0.15)
    start = time.perf_counter()
    res = await r.run("get_contract", {"customer_id": "C001"})
    assert (res.error.code, res.attempts) == ("TIMEOUT", 2) and time.perf_counter() - start < 1.0
    slow = await r.run("list_invoices", {"customer_id": "C001"})
    assert slow.ok and slow.latency_ms >= 20


def test_personas(store):
    p = store.list_personas()
    assert len(p) == 7 and p[0] == {"customer_id": "C001", "name": "Alice Martin",
                                    "email": "alice@example.com", "tier": "pro", "card_last4": "4242"}
