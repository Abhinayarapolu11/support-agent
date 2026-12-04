"""Operator console backend: auth, queries, metrics, live bus, static UI."""
import asyncio

import httpx
import pytest

from helpers import parse_sse


def make_client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def chat(c, sid, text, confirm=None):
    body = {"session_id": sid, "text": text, **({"confirm": confirm} if confirm else {})}
    return parse_sse((await c.post("/api/chat", json=body)).text)


# ------------------------------------------------------------------ pure parts

def test_percentile_and_metrics():
    from app.obs.metrics import percentile, summarize

    assert percentile([], 50) == 0.0
    assert percentile([10, 20, 30, 40], 50) == 20 and percentile([10, 20, 30, 40], 95) == 40

    def trace(latency, llm_steps, llm_calls, source, escalation=None, tool_error=False, at=120.0):
        spans = [{"kind": "tool", "status": "error" if tool_error else "ok", "meta": {}}]
        if llm_calls:
            spans.append({"kind": "llm", "status": "ok", "meta": {"provider": "groq-main"}})
        return {"recorded_at": at, "spans": spans,
                "outcome": {"source": source, "escalation": escalation},
                "totals": {"latency_ms": latency, "llm_steps": llm_steps, "llm_calls": llm_calls,
                           "input_tokens": 100 * llm_calls, "output_tokens": 20 * llm_calls,
                           "cost_usd_est": 0.001 * llm_calls, "cost_usd_actual": 0.0}}

    m = summarize([
        trace(100, 0, 0, "template"),
        trace(300, 1, 1, "llm", at=130.0),
        trace(500, 1, 0, "fallback", escalation="tool_failure", tool_error=True, at=200.0),
        trace(900, 0, 0, "template", escalation="user_request", at=210.0),
    ])
    assert m["turns"] == 4 and m["no_llm_share"] == 0.5 and m["llm_calls"] == 1
    assert (m["input_tokens"], m["output_tokens"]) == (100, 20)
    assert m["cost_usd_est"] == pytest.approx(0.001) and m["cost_usd_actual"] == 0.0
    assert (m["latency_p50_ms"], m["latency_p95_ms"]) == (300.0, 900.0)
    assert (m["fallback_rate"], m["escalation_rate"], m["tool_failure_rate"]) == (0.25, 0.5, 0.25)
    assert m["providers"] == {"groq-main": 1}
    assert [(s["minute"], s["turns"]) for s in m["series"]] == [(120, 2), (180, 2)]
    assert summarize([])["turns"] == 0 and summarize([])["no_llm_share"] == 0.0


async def test_bus_drops_oldest_for_slow_subscribers():
    from app.obs.bus import EventBus

    bus = EventBus(max_queue=2)
    async with bus.subscribe() as q:
        assert bus.subscriber_count == 1
        for i in range(3):
            bus.publish({"n": i})
        assert [q.get_nowait()["n"], q.get_nowait()["n"]] == [1, 2]
    assert bus.subscriber_count == 0


def test_cookie_signing(test_settings):
    from app.api.console import cookie_valid, make_cookie

    s = test_settings(admin_token="s3cret")
    cookie = make_cookie(s, now=1000)
    assert cookie_valid(s, cookie, now=1001)
    assert not cookie_valid(s, cookie, now=1000 + 13 * 3600)                      # expired
    assert not cookie_valid(s, cookie[:-1] + ("0" if cookie[-1] != "0" else "1"), now=1001)
    assert not cookie_valid(test_settings(admin_token="other"), cookie, now=1001)  # other secret
    assert not cookie_valid(s, None) and not cookie_valid(s, "junk")


async def test_in_memory_store_queries():
    from app.session.store import InMemorySessionStore

    store = InMemorySessionStore()
    a, b = await store.create(), await store.create()
    await asyncio.sleep(0.01)
    await store.save(a)                                   # a is now the most recently updated
    rows = await store.list_sessions()
    assert [r["session_id"] for r in rows] == [a.session_id, b.session_id]
    assert rows[0]["turns"] == 0 and rows[0]["verified"] is False
    await store.append_trace(a.session_id, {"n": 1})
    await store.append_trace(b.session_id, {"n": 2})
    recent = await store.recent_traces()
    assert [t["n"] for t in recent] == [2, 1] and "recorded_at" in recent[0]
    assert await store.recent_traces(since=recent[0]["recorded_at"]) == []
    assert await store.list_traces(a.session_id) == [{"n": 1}]       # per-session list unchanged


# ------------------------------------------------------------------ auth modes

async def test_console_open_in_fake_mode_without_token(test_settings):
    from app.main import create_app

    async with make_client(create_app(test_settings())) as c:
        assert (await c.get("/api/console/me")).json() == {"ok": True, "mode": "open"}


@pytest.mark.parametrize("overrides", [{"enable_admin": False}, {"llm_mode": "live"}])
async def test_console_off(test_settings, overrides):
    from app.main import create_app

    async with make_client(create_app(test_settings(**overrides))) as c:
        assert (await c.get("/api/console/me")).status_code == 404
        assert (await c.post("/api/console/login", json={"token": "x"})).status_code == 404


async def test_console_token_login(test_settings):
    from app.main import create_app

    async with make_client(create_app(test_settings(admin_token="s3cret"))) as c:
        assert (await c.get("/api/console/sessions")).status_code == 401
        assert (await c.post("/api/console/login", json={"token": "nope"})).status_code == 401
        assert (await c.get("/api/console/me", headers={"X-Admin-Token": "s3cret"})).status_code == 200
        login = await c.post("/api/console/login", json={"token": "s3cret"})
        assert login.status_code == 200 and "httponly" in login.headers["set-cookie"].lower()
        assert (await c.get("/api/console/me")).status_code == 200          # cookie now sent
        await c.post("/api/console/logout")
        c.cookies.clear()
        assert (await c.get("/api/console/me")).status_code == 401


# ------------------------------------------------------------------ data endpoints

async def test_console_sessions_traces_metrics_tickets(test_settings):
    from app.main import create_app

    app = create_app(test_settings())
    async with make_client(app) as c:
        sid = (await c.post("/api/sessions")).json()["session_id"]
        await chat(c, sid, "Hi")
        await chat(c, sid, "What plan am I on? alice@example.com, card ending in 4242")
        await chat(c, sid, "Let me talk to a human")

        rows = (await c.get("/api/console/sessions")).json()
        row = next(r for r in rows if r["session_id"] == sid)
        assert row["turns"] == 3 and row["verified"] and row["escalated"] and row["customer_name"] == "Alice Martin"

        detail = (await c.get(f"/api/console/sessions/{sid}")).json()
        assert len(detail["messages"]) == 6 and len(detail["traces"]) == 3
        assert detail["traces"][0]["outcome"] == {"intent": "greeting", "source": "template", "escalation": None,
                                                  "guards": []}
        assert detail["traces"][2]["outcome"]["escalation"] == "user_request"
        spans = detail["traces"][1]["spans"]
        step = next(s for s in spans if s["name"] == "step:verify_identity")
        tool = next(s for s in spans if s["name"] == "verify_identity")
        assert tool["kind"] == "tool" and tool["parent_id"] == step["span_id"]
        assert (await c.get("/api/console/sessions/nope")).status_code == 404

        m = (await c.get("/api/console/metrics")).json()
        assert m["turns"] == 3 and m["no_llm_share"] == 1.0 and m["escalation_rate"] == pytest.approx(1 / 3)

        tickets = (await c.get("/api/console/tickets")).json()
        assert tickets[0]["reason"] == "user_request" and tickets[0]["created_at"] > 0
        assert (await c.get("/api/console/providers")).json()[0]["name"] == "demo-fake"
        assert (await c.post("/api/console/chaos", json={"tool_failure_rate": {"get_contract": 1.0}})).json()[
            "tool_failure_rate"] == {"get_contract": 1.0}


async def test_finished_turns_are_published(test_settings):
    from app.main import create_app

    app = create_app(test_settings())
    bus = app.state.context.bus
    async with make_client(app) as c, bus.subscribe() as queue:
        sid = (await c.post("/api/sessions")).json()["session_id"]
        await chat(c, sid, "Hi")
        event = queue.get_nowait()
        assert event["type"] == "trace" and event["session_id"] == sid and "totals" in event["trace"]


async def test_console_ui_is_served_when_built(test_settings, tmp_path):
    from app.main import create_app

    (tmp_path / "index.html").write_text("<!doctype html><title>Console</title>", encoding="utf-8")
    async with make_client(create_app(test_settings(console_dir=tmp_path))) as c:
        r = await c.get("/console/")
        assert r.status_code == 200 and "<title>Console</title>" in r.text
    async with make_client(create_app(test_settings(console_dir=tmp_path / "missing"))) as c:
        assert (await c.get("/console/")).status_code == 404
