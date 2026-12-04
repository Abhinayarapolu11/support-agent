"""Postgres stores (marker db) and the light evals (markers embed, live_llm)."""
import os

import pytest
import yaml

from helpers import DATA

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


# ------------------------------------------------------------------ Postgres

@pytest.mark.db
@needs_db
async def test_pg_session_store_roundtrip():
    from app.agent.state import Message
    from app.session.pg import PgSessionStore

    store = await PgSessionStore.connect(os.environ["DATABASE_URL"])
    s = await store.create()
    s.history.append(Message(role="user", text="hi", mode="voice", ts=1.0))
    s.slots["email"] = "alice@example.com"
    await store.save(s)
    got = await store.get(s.session_id)
    assert got.history[0].mode == "voice" and got.slots == {"email": "alice@example.com"}
    assert await store.get("missing") is None
    await store.append_trace(s.session_id, {"n": 1})
    assert await store.list_traces(s.session_id) == [{"n": 1}]
    await store.close()


@pytest.mark.db
@needs_db
def test_pg_vector_index(chunks, hash_embedder):
    from app.rag.pg_index import PgVectorIndex

    idx = PgVectorIndex(os.environ["DATABASE_URL"], hash_embedder, table="chunks_test")
    idx.reset()
    idx.add(chunks)
    target = next(c for c in chunks if c.doc_id == "enterprise-sso-guide")
    hits = idx.search(target.text, k=3)
    assert hits[0][0].chunk_id == target.chunk_id and hits[0][1] == pytest.approx(1.0, abs=1e-4)
    assert all(c.tier in {"all", "pro"} for c, _ in idx.search("refund", k=10, tiers={"all", "pro"}))
    assert set(idx.score("refund", [target.chunk_id])) == {target.chunk_id}


# ------------------------------------------------------------------ retrieval eval

@pytest.mark.embed
def test_retrieval_quality(chunks):
    from app.config import Settings
    from app.rag.confidence import assess
    from app.rag.embedder import FastEmbedEmbedder
    from app.rag.retriever import build_retriever

    spec = yaml.safe_load((DATA / "eval" / "retrieval.yaml").read_text(encoding="utf-8"))
    r = build_retriever(chunks, FastEmbedEmbedder())
    hits = [any(x.chunk.doc_id in q["expect"] for x in r.search(q["q"], k=3, tier=q["tier"]))
            for q in spec["questions"]]
    misses = [q["q"] for q, ok in zip(spec["questions"], hits) if not ok]
    assert sum(hits) / len(hits) >= 0.80, misses
    s = Settings()
    def level(q: str, tier: str | None) -> str:
        return assess(r.search(q, k=3, tier=tier), s.retrieval_high, s.retrieval_low,
                      query=q, mid=s.retrieval_mid).level
    # Every help question must get an answer attempt; every off-topic one must be "low".
    not_answered = [q["q"] for q in spec["questions"] if level(q["q"], q["tier"]) == "low"]
    assert not not_answered, not_answered
    answered_off = [q for q in spec["off_topic"] if level(q, None) != "low"]
    assert not answered_off, answered_off


# ------------------------------------------------------------------ conversation eval

@pytest.mark.live_llm
async def test_conversation_eval():
    from evals.run_conversations import run_all

    report = await run_all(DATA / "eval" / "conversations.yaml", live=bool(os.environ.get("EVAL_LIVE")))
    failed = [r for r in report if not r["passed"]]
    assert not failed, failed
