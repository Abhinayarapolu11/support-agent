"""Customers in Postgres (marker db), and the operator console's log lines."""
import logging
import os
from datetime import date

import httpx
import psycopg
import pytest

from helpers import DATA, parse_sse

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
def pg_store():
    """Its own schema, so the tests never touch the app's customers."""
    from app.tools.pg_store import PgCustomerStore

    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS store_test CASCADE")
        conn.execute("CREATE SCHEMA store_test")
        yield PgCustomerStore(psycopg.conninfo.make_conninfo(dsn, options="-c search_path=store_test"),
                              DATA / "customers.json")
        conn.execute("DROP SCHEMA store_test CASCADE")


@pytest.mark.db
@needs_db
def test_pg_customers_match_the_json(pg_store):
    from app.tools.store import CustomerStore

    memory = CustomerStore.from_json(DATA / "customers.json")
    for cid in memory._order:
        assert pg_store.get(cid) == memory.get(cid)
    assert pg_store.list_personas() == memory.list_personas()
    assert pg_store.find_by_email(" Alice@Example.com ").customer_id == "C001"
    assert pg_store.get("nope") is None and pg_store.find_by_email("x@y.z") is None


@pytest.mark.db
@needs_db
def test_pg_changes_survive_a_restart_until_reset(pg_store):
    from app.tools.pg_store import PgCustomerStore

    pg_store.mark_refunded("C001", "INV-10001")
    pg_store.set_tier("C001", "free")
    pg_store.set_cancel_at_period_end("C001")
    assert pg_store.add_ticket("C001", "callback", "Call Alice").ticket_id == "TCK-0001"

    again = PgCustomerStore(pg_store._dsn, DATA / "customers.json")          # what a restart does
    alice = again.get("C001")
    assert alice.tier == "free" and alice.contract.cancel_at_period_end
    assert [i.refunded for i in alice.invoices if i.invoice_id == "INV-10001"] == [True]
    assert [t.summary for t in again.tickets] == ["Call Alice"]

    again._conn.close()                                                      # a dropped connection heals
    again.reset()
    assert again.get("C001").tier == "pro" and again.tickets == []


@pytest.mark.db
@needs_db
async def test_a_dead_database_is_a_failed_tool_not_a_crash(pg_store):
    from app.tools.impl import ToolFailure

    pg_store._conn.close()
    pg_store._dsn = "postgresql://nobody@127.0.0.1:1/none"
    with pytest.raises(ToolFailure) as err:
        pg_store.get("C001")
    assert err.value.retryable


# ------------------------------------------------------------------ logs and reset

async def test_console_logs_and_demo_reset(test_settings):
    from app.main import create_app

    app = create_app(test_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        seen = (await c.get("/api/console/logs")).json()
        last = seen[-1]["id"] if seen else 0
        sid = (await c.post("/api/sessions")).json()["session_id"]
        text = "I want a refund for INV-10001, I'm alice@example.com and my card ends in 4242"
        events = parse_sse((await c.post("/api/chat", json={"session_id": sid, "text": text})).text)
        assert events
        lines = (await c.get(f"/api/console/logs?after={last}")).json()
        messages = [line["message"] for line in lines if line["session_id"] == sid]
        assert any(m.startswith("tool verify_identity: ok") for m in messages)
        assert messages[-1].startswith("chat turn done: refund")
        assert "alice@example.com" not in str(lines) and "4242" not in str(lines)      # no customer text

        store = app.state.context.store
        store.set_tier("C001", "free")
        store.add_ticket("C001", "callback", "x")
        assert (await c.post("/api/console/reset-demo")).json() == {"ok": True}
        assert store.get("C001").tier == "pro" and store.tickets == []


def test_log_buffer_keeps_failed_requests_and_errors():
    from app.obs.logs import LogBuffer

    buffer, access = LogBuffer(), logging.getLogger("uvicorn.access")
    for status in (200, 503):
        args = ("1.2.3.4:5", "POST", "/api/voice/transcribe?session_id=abc", "1.1", status)
        buffer.handle(access.makeRecord(access.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None))
    assert [(x["level"], x["message"]) for x in buffer.after()] == [
        ("warning", "POST /api/voice/transcribe returned 503")]
    try:
        date(2026, 13, 1)
    except ValueError as exc:
        buffer.handle(access.makeRecord("app.turn", logging.ERROR, "", 0, "turn crashed", (),
                                        (type(exc), exc, exc.__traceback__)))
    assert "ValueError" in buffer.after(1)[0]["detail"]
