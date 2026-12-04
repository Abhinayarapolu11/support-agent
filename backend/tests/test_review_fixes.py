"""Regression tests for the code-review fixes (added after the original spec)."""
import json

import httpx
import psycopg
import pytest


# ------------------------------------------------------------------ intent routing

def test_embeddings_cannot_pick_escalation_or_actions(hash_embedder):
    from app.text.intent import IntentClassifier, IntentSpec

    spec = IntentSpec.model_validate({
        "intents": [
            {"name": "talk_to_human", "priority": 1, "patterns": [], "exemplars": ["help me with my account"]},
            {"name": "policy_question", "priority": 2, "patterns": [], "exemplars": ["quantum flux capacitor"]},
        ],
        "action_intents": [], "yes_patterns": [], "no_patterns": [],
        "question_patterns": [], "request_patterns": [],
        "embedding_intents": ["policy_question"],
    })
    clf = IntentClassifier(spec, hash_embedder)
    assert clf.classify("help me with my account").intent == "unknown"      # exact match, but not allowed
    assert clf.classify("quantum flux capacitor").intent == "policy_question"


@pytest.mark.parametrize("text,not_intent", [
    ("Can I get help with my account?", "talk_to_human"),
    ("My invoice looks wrong", "account_status"),
    ("Can I pause my subscription?", "account_status"),
    ("my login is broken", "reset_2fa"),
])
def test_vague_messages_are_not_misrouted(classifier, text, not_intent):
    assert classifier.classify(text).intent != not_intent


@pytest.mark.parametrize("text", ["What's my plan?", "What plan am I on?", "When does my contract renew?"])
def test_account_status_rules_still_match(classifier, text):
    assert classifier.classify(text).intent == "account_status"


def test_default_threshold_suits_bge(test_settings):
    from app.text.intent import IntentClassifier

    assert test_settings().intent_sim_threshold == 0.75
    assert IntentClassifier.__init__.__defaults__[0] == 0.75


# ------------------------------------------------------------------ LLM output

async def test_demo_llm_quotes_the_most_informative_sentence():
    from app.llm.base import LLMMessage
    from app.llm.fake import DemoFakeLLM

    payload = {"question": "q", "tier": None, "recent": [], "evidence": [
        {"id": "E1", "text": "Refund window"},
        {"id": "E2", "text": "Pro customers can request a refund within 14 days."},
    ]}
    r = await DemoFakeLLM().generate([LLMMessage("user", json.dumps(payload))], max_tokens=50)
    assert r.text == "Pro customers can request a refund within 14 days. [E2]"


def test_strip_reasoning():
    from app.llm.openai_compat import strip_reasoning

    assert strip_reasoning("<think>plan it</think>Answer [E1].") == "Answer [E1]."
    assert strip_reasoning("<think>never closed") == ""
    assert strip_reasoning("Plain answer.") == "Plain answer."


def test_token_limits_leave_room_for_reasoning(test_settings):
    from app.agent import machine

    assert machine.INTENT_MAX_TOKENS >= 200 and machine.PLANNER_MAX_TOKENS >= 400
    assert test_settings().answer_max_tokens >= 600


# ------------------------------------------------------------------ Postgres reconnect (no database needed)

async def test_pg_store_reconnects_once_on_dead_connection(monkeypatch):
    from app.session.pg import PgSessionStore

    store = PgSessionStore("postgresql://unused")
    conns = iter([object(), object()])
    dropped: list[int] = []

    async def fake_ready():
        return next(conns)

    async def fake_drop():
        dropped.append(1)

    monkeypatch.setattr(store, "_ready", fake_ready)
    monkeypatch.setattr(store, "_drop", fake_drop)
    seen = []

    async def op(conn):
        seen.append(conn)
        if len(seen) == 1:
            raise psycopg.OperationalError("server closed the connection")
        return "ok"

    assert await store._run(op) == "ok"
    assert len(seen) == 2 and seen[0] is not seen[1] and dropped == [1]


# ------------------------------------------------------------------ admin token

async def test_admin_token_protects_chaos(test_settings):
    from app.main import create_app

    app = create_app(test_settings(admin_token="s3cret"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/admin/chaos")).status_code == 404          # old public route is gone
        assert (await c.get("/api/console/chaos")).status_code == 401
        assert (await c.post("/api/console/chaos", json={})).status_code == 401
        assert (await c.get("/api/console/chaos", headers={"X-Admin-Token": "wrong"})).status_code == 401
        ok = await c.post("/api/console/chaos", json={"tool_failure_rate": {"get_contract": 1.0}},
                          headers={"X-Admin-Token": "s3cret"})
        assert ok.status_code == 200 and ok.json()["tool_failure_rate"] == {"get_contract": 1.0}


# ------------------------------------------------------------------ live Groq run fixes

@pytest.mark.parametrize("raw", [
    "Refunds within 14 days 【E1】.",
    "Refunds within 14 days 【E1†L1-L2】.",
    "Refunds within 14 days [E1, E1].",
])
def test_native_citation_styles_are_accepted(raw):
    from app.agent.verify import verify_answer
    from app.rag.evidence import EvidenceItem

    ev = [EvidenceItem("E1", "refunds-pro#0", "refunds-pro", "Refunds", "Refund within 14 days of the invoice.")]
    v = verify_answer(raw, ev)
    assert v.ok, v.reasons
    assert v.cited == ["E1"] and "【" not in v.clean_text and "[" not in v.clean_text


def test_fallback_quotes_sentences_not_headings():
    from app.agent.machine import _best_sentences
    from app.rag.evidence import EvidenceItem

    def item(i, text):
        return EvidenceItem(f"E{i}", "c", "refunds-pro", "Refunds", text)

    ev = [item(1, "Refund limit"), item(2, "A single Pro refund can be at most $500."),
          item(3, "Refund window"), item(4, "Pro customers can request a refund within 14 days of the invoice date.")]
    picked = _best_sentences("What is the refund policy for Pro plans?", ev, 2)
    assert [e.eid for e in picked] == ["E2", "E4"]


def test_provider_keys_are_read_from_dotenv(tmp_path, monkeypatch, test_settings):
    import app.llm.providers as providers

    (tmp_path / ".env").write_text("GROQ_API_KEY=from-dotenv\n", encoding="utf-8")
    monkeypatch.setattr(providers, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert providers.build_router(test_settings(llm_mode="live")).status()[0]["name"] == "groq-main"


def test_everyday_phrasing_adds_policy_words():
    from app.text.expand import expand_query

    assert "refund" in expand_query("Can I get my money back?")
    assert "uptime" in expand_query("how much downtime do you allow")
    assert expand_query("hello there") == "hello there"


async def test_insufficient_answer_offers_a_human_instead_of_quoting(make_agent):
    from helpers import last_message, step_status

    h = make_agent(["INSUFFICIENT"])
    sid = await h.new_session()
    events = await h.turn(sid, "What is your refund policy?")
    assert step_status(events, "verify_answer") == "failed"
    msg = last_message(events).data
    assert msg["source"] == "template" and "Talk to a human" in msg["suggestions"]


def test_thousands_separators_match_policy_numbers():
    from app.agent.verify import verify_answer
    from app.rag.evidence import EvidenceItem

    ev = [EvidenceItem("E1", "c", "refunds-enterprise", "Refunds", "A single Enterprise refund can be at most $5000.")]
    assert verify_answer("Enterprise refunds go up to $5,000 [E1].", ev).ok
    assert not verify_answer("Enterprise refunds go up to $6,000 [E1].", ev).ok


def test_answer_evidence_drops_headings_and_citations_are_unique():
    from app.agent.machine import _answer_evidence, _cite_unique
    from app.rag.evidence import EvidenceItem

    def item(i, doc, text):
        return EvidenceItem(f"E{i}", f"{doc}#0", doc, doc, text)

    raw = [item(1, "refunds-pro", "Refund limit"), item(2, "refunds-pro", "A single Pro refund can be at most $500."),
           item(3, "refunds-pro", "Refund window"), item(4, "refunds-pro", "Pro customers can request a refund within 14 days.")]
    ev = _answer_evidence(raw, 6)
    assert [(e.eid, e.text[:8]) for e in ev] == [("E1", "A single"), ("E2", "Pro cust")]
    assert len(_cite_unique(ev)) == 1
