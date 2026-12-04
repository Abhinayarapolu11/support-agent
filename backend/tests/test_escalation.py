"""Questions the agent cannot answer go to a person, with a ticket they can reply to."""
from helpers import first, last_message

WEATHER = "Do you have a policy on the weather?"


async def test_unanswered_question_opens_a_ticket_with_the_question(make_agent):
    h = make_agent()
    sid = await h.new_session()
    events = await h.turn(sid, WEATHER)
    assert first(events, "escalation").data["reason"] == "low_confidence"
    text = last_message(events).data["text"]
    assert "TCK-0001" in text and "send me your address" in text
    assert "weather" in h.store.tickets[0].summary.lower()


async def test_later_questions_join_the_same_ticket_and_an_email_is_kept(make_agent):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, WEATHER)
    events = await h.turn(sid, "write me a poem about cats")
    assert "TCK-0001" in last_message(events).data["text"] and len(h.store.tickets) == 1
    assert "poem about cats" in h.store.tickets[0].summary

    reply = last_message(await h.turn(sid, "my email is alice@example.com")).data["text"]
    assert "alice@example.com" in reply and "TCK-0001" in reply
    assert "Reply to alice@example.com" in h.store.tickets[0].summary
    again = last_message(await h.turn(sid, WEATHER)).data["text"]
    assert "send me your address" not in again                                   # asked once, answered


async def test_off_topic_is_low_priority_and_verified_customers_are_not_asked_for_an_email(make_agent):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, "alice@example.com, card ending in 4242")
    text = last_message(await h.turn(sid, "write me a poem about cats")).data["text"]
    assert "send me your address" not in text
    assert (h.store.tickets[0].priority, h.store.tickets[0].customer_id) == ("low", "C001")


async def test_signing_in_after_a_handoff_still_signs_in(make_agent):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, "Let me talk to a human")
    events = await h.turn(sid, "alice@example.com, card ending in 4242")
    assert "verified" in last_message(events).data["text"]
    assert "Reply to alice@example.com" in h.store.tickets[0].summary


# ------------------------------------------------------------------ the visitor's own traces

async def test_visitor_traces_can_be_turned_off(test_settings):
    import httpx

    from app.main import create_app

    for shown in (True, False):
        app = create_app(test_settings(show_traces=shown))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            sid = (await c.post("/api/sessions")).json()["session_id"]
            await c.post("/api/chat", json={"session_id": sid, "text": "hello"})
            res = await c.get(f"/api/sessions/{sid}/traces")
            assert res.status_code == (200 if shown else 404)
            if shown:
                assert len(res.json()) == 1 and res.json()[0]["session_id"] == sid
            assert (await c.get("/api/sessions/nope/traces")).status_code == 404
