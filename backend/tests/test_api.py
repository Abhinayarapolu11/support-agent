"""HTTP + SSE + WebSocket API. Runs in LLM_MODE=fake with the hash embedder."""
import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from helpers import parse_sse


@pytest.fixture
def app(test_settings):
    from app.main import create_app

    return create_app(test_settings())


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def new_session(client) -> str:
    r = await client.post("/api/sessions")
    assert r.status_code == 200
    return r.json()["session_id"]


async def chat(client, sid, text, confirm=None):
    body = {"session_id": sid, "text": text}
    if confirm:
        body["confirm"] = confirm
    r = await client.post("/api/chat", json=body)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    return parse_sse(r.text)


async def test_chat_roundtrip(client):
    sid = await new_session(client)
    events = await chat(client, sid, "Hi")
    assert events[0]["type"] == "turn_started" and events[-1]["type"] == "done"
    assert any(e["type"] == "message" and e["data"]["source"] == "template" for e in events)
    s = (await client.get(f"/api/sessions/{sid}")).json()
    assert s["session_id"] == sid and s["verified"] is False
    assert [m["role"] for m in s["messages"]] == ["user", "assistant"]
    # Traces are operator data: never in the customer stream, only in the console.
    assert not any(e["type"] == "trace" for e in events)
    for step in (e for e in events if e["type"] == "step"):
        assert set(step["data"]) == {"step_id", "name", "label", "status"}
    assert (await client.get(f"/api/traces/{sid}")).status_code == 404
    traces = (await client.get(f"/api/console/sessions/{sid}")).json()["traces"]
    assert len(traces) == 1 and "totals" in traces[0]


async def test_chat_errors(client):
    assert (await client.post("/api/chat", json={"session_id": "nope", "text": "hi"})).status_code == 404
    assert (await client.post("/api/chat", json={"session_id": "x"})).status_code == 422
    assert (await client.get("/api/sessions/nope")).status_code == 404


async def test_refund_with_confirm_over_http(client):
    sid = await new_session(client)
    events = await chat(client, sid, "I want a refund for INV-10001. alice@example.com, card ending in 4242")
    assert not any(e["type"] in ("tool_call", "tool_result", "trace") for e in events)
    assert "card_last4" not in str(events) and "customer_id" not in str(events)
    cr = next(e for e in events if e["type"] == "confirm_request")["data"]
    done = await chat(client, sid, "", confirm={"action_id": cr["action_id"], "approve": True})
    assert "CONF-" in [e for e in done if e["type"] == "message"][-1]["data"]["text"]
    s = (await client.get(f"/api/sessions/{sid}")).json()
    assert s["verified"] is True and s["customer_name"] == "Alice Martin" and s["tier"] == "pro"


async def test_kb_demo_health(client):
    docs = (await client.get("/api/kb/docs")).json()
    assert {"doc_id": "refunds-pro", "title": "Refunds on the Pro plan", "tier": "pro", "topic": "refunds"} in docs
    doc = (await client.get("/api/kb/docs/refunds-pro")).json()
    assert "14 days" in doc["markdown"]
    assert (await client.get("/api/kb/docs/nope")).status_code == 404
    people = (await client.get("/api/demo/customers")).json()
    assert len(people) == 7 and people[0]["email"] == "alice@example.com"
    assert (await client.get("/api/health")).json() == {"status": "ok"}      # no provider details in public
    health = (await client.get("/api/console/health")).json()
    assert health["llm"][0]["name"] == "demo-fake" and health["db"] == "memory"


async def test_chaos_admin(client):
    assert (await client.get("/api/console/chaos")).json()["tool_failure_rate"] == {}
    r = await client.post("/api/console/chaos", json={"tool_failure_rate": {"get_contract": 1.0}})
    assert r.status_code == 200
    assert (await client.get("/api/console/chaos")).json()["tool_failure_rate"] == {"get_contract": 1.0}
    sid = await new_session(client)
    events = await chat(client, sid, "What plan am I on? alice@example.com, card ending in 4242")
    assert any(e["type"] == "escalation" for e in events)


async def test_no_operator_routes_on_customer_api(test_settings):
    from app.main import create_app

    for settings in (test_settings(), test_settings(enable_admin=False)):
        app = create_app(settings)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.get("/api/admin/chaos")).status_code == 404
            assert (await c.post("/api/admin/chaos", json={})).status_code == 404
            assert (await c.get("/api/traces/anything")).status_code == 404


def receive_turn(ws) -> list[dict]:
    events = []
    while True:
        ev = ws.receive_json()
        events.append(ev)
        if ev["type"] == "done":
            return events


def test_voice_websocket(app):
    with TestClient(app) as tc:
        sid = tc.post("/api/sessions").json()["session_id"]
        with tc.websocket_connect(f"/api/voice?session_id={sid}") as ws:
            ws.send_json({"type": "user_utterance", "text": "Hello"})
            events = receive_turn(ws)
            kinds = [e["type"] for e in events]
            assert kinds[0] == "turn_started" and "message" in kinds and "speak" in kinds
            assert not {"trace", "tool_call", "tool_result"} & set(kinds)
            assert events[0]["data"]["mode"] == "voice"
            ws.send_json({"type": "interrupt"})                 # nothing running: no reply
            ws.send_json({"type": "user_utterance", "text": "thanks"})
            assert receive_turn(ws)[0]["type"] == "turn_started"
        msgs = tc.get(f"/api/sessions/{sid}").json()["messages"]
        assert msgs[0]["mode"] == "voice" and len(msgs) == 4


def test_voice_unknown_session(app):
    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect) as e:
            with tc.websocket_connect("/api/voice?session_id=nope") as ws:
                ws.receive_json()
        assert e.value.code == 4404
