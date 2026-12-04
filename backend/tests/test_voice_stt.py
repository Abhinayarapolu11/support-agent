"""Voice: server transcription, spoken details, and bare card digits."""
import httpx
import pytest
from fastapi.testclient import TestClient

from helpers import last_message

from app.config import Settings
from app.text.extract import extract_entities
from app.text.redact import redact
from app.text.spoken import tidy_spoken
from app.voice_stt import SttUnavailable, Transcriber

WAV = b"RIFF" + b"\0" * 100


@pytest.fixture
def app(test_settings):
    from app.main import create_app

    return create_app(test_settings())


@pytest.mark.parametrize("said,written", [
    ("My email is alice at example.com, and my card ends in 4242.", "alice@example.com"),
    ("alice at example dot com, card ending in 4 2 4 2", "alice@example.com"),
    ("mateo dot valdez at example dot com", "mateo.valdez@example.com"),
])
def test_spoken_email(said, written):
    assert extract_entities(tidy_spoken(said)).emails == [written]


@pytest.mark.parametrize("said", ["card ending in 4 2 4 2", "card ending in 42 42", "card ending in 4-2-4-2"])
def test_spoken_card_digits(said):
    assert extract_entities(tidy_spoken(said)).card_last4 == "4242"


@pytest.mark.parametrize("said", [
    "I want a refund for invoice 10001.", "refund INV 10001", "refund I-N-V 10,001",
    "refund invoice number 1 0 0 0 1", "refund INV-10001",
])
def test_spoken_invoice(said):
    assert extract_entities(tidy_spoken(said)).invoice_ids == ["INV-10001"]


@pytest.mark.parametrize("said", [
    "I was looking at example.com yesterday", "It costs $10,001", "Call me at 3 or 4", "We have 10, 20 or 30 agents",
    "What happens on 12-05-2026?", "Yes.",
])
def test_ordinary_speech_is_left_alone(said):
    assert tidy_spoken(said) == said


def _transcriber(handler, mode="live"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Transcriber(Settings(llm_mode=mode), client=client, api_key="test")


async def test_transcribe_tidies_and_drops_invented_words():
    body = {"text": "ignored", "segments": [
        {"text": " Refund invoice 10001.", "no_speech_prob": 0.01, "avg_logprob": -0.2},
        {"text": " Thanks for watching!", "no_speech_prob": 0.9, "avg_logprob": -1.2}]}
    t = _transcriber(lambda req: httpx.Response(200, json=body))
    assert await t.transcribe(WAV) == "Refund invoice INV-10001."


async def test_transcribe_reports_unavailable():
    with pytest.raises(SttUnavailable):
        await _transcriber(lambda req: httpx.Response(429)).transcribe(WAV)
    assert not _transcriber(lambda req: httpx.Response(200), mode="fake").available


def test_transcribe_endpoint_checks_its_input(app):
    with TestClient(app) as tc:
        sid = tc.post("/api/sessions").json()["session_id"]
        assert tc.post("/api/voice/transcribe?session_id=nope", content=WAV).status_code == 404
        assert tc.post(f"/api/voice/transcribe?session_id={sid}", content=b"hello").status_code == 415
        assert tc.post(f"/api/voice/transcribe?session_id={sid}", content=b"RIFF" + b"\0" * 1_000_001).status_code == 413
        assert tc.post(f"/api/voice/transcribe?session_id={sid}", content=WAV).status_code == 503  # fake mode


@pytest.mark.parametrize("reply", ["4242", "It's 4242.", "card 4242"])
async def test_bare_digits_answer_the_card_question(make_agent, reply):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, "What plan am I on?")
    await h.turn(sid, "alice@example.com")
    events = await h.turn(sid, reply)
    assert "Pro plan" in last_message(events).data["text"]
    assert (await h.state(sid)).verified_customer_id


async def test_bare_digits_retry_after_a_wrong_card(make_agent):
    h = make_agent()
    sid = await h.new_session()
    await h.turn(sid, "What plan am I on? alice@example.com, card ending in 0000")
    await h.turn(sid, "alice@example.com 4242")
    assert (await h.state(sid)).verified_customer_id


@pytest.mark.parametrize("text,masked", [
    ("4242", "[CARD]"), ("It's 4242.", "It's [CARD]."), ("alice@example.com 4242", "[EMAIL] [CARD]"),
    ("Refund INV-10001", "Refund INV-10001"), ("Is it $2000?", "Is it $2000?"),
])
def test_bare_digits_never_reach_the_llm(text, masked):
    assert redact(text) == masked


@pytest.mark.parametrize("said", ["my card is 4242", "alice@example.com card 4242", "card number 4242"])
def test_card_said_without_ending_in(said):
    assert extract_entities(said).card_last4 == "4242"
    assert "4242" not in redact(said + " and I would like a refund please")
    assert extract_entities("card 4242 4242 4242 4242").card_last4 is None
