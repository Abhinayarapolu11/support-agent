"""Embedder, chunker, indexes, hybrid retrieval, confidence, evidence."""
import numpy as np
import pytest

from helpers import make_chunk, scored


# ------------------------------------------------------------------ embedder + chunker

def test_hash_embedder(hash_embedder):
    from app.rag.embedder import HashEmbedder

    v = hash_embedder.embed(["refund window days", "refund window days", ""])
    assert v.shape == (3, 256) and v.dtype == np.float32
    assert np.linalg.norm(v[0]) == pytest.approx(1.0, abs=1e-5)
    assert float(v[0] @ v[1]) == pytest.approx(1.0, abs=1e-5)
    assert not v[2].any()
    assert np.allclose(HashEmbedder().embed(["Refund window days"]), v[:1])  # deterministic, case-insensitive
    assert HashEmbedder(dim=64).embed(["x"]).shape == (1, 64)


def test_chunk_real_docs(rendered_docs, chunks):
    by_doc = {}
    for c in chunks:
        by_doc.setdefault(c.doc_id, []).append(c)
        assert c.text.strip()
    pro = by_doc["refunds-pro"]
    assert [c.chunk_id for c in pro] == ["refunds-pro#0", "refunds-pro#1"]
    assert [c.heading for c in pro] == ["Refund window", "Refund limit"]
    assert pro[0].tier == "pro" and pro[0].topic == "refunds" and pro[0].title == "Refunds on the Pro plan"
    for doc in rendered_docs:
        body = doc.markdown.split("\n", 1)[1]
        joined = " ".join(c.text for c in by_doc[doc.doc_id])
        assert joined.split() == body.split()


def test_chunk_splits_long_sections():
    from app.policy.render_docs import RenderedDoc
    from app.rag.chunker import chunk_markdown

    para = lambda w: " ".join([w] * 100)
    md = f"# T\n\nintro text here\n\n## A\n{para('one')}\n\n{para('two')}\n\n{para('three')}\n\n## B\n{' '.join(['big'] * 300)}\n"
    doc = RenderedDoc(doc_id="d", title="T", tier="all", topic="t", markdown=md)
    out = chunk_markdown(doc, max_words=220)
    assert [c.heading for c in out] == ["T", "A", "A", "B"]
    assert [c.chunk_id for c in out] == ["d#0", "d#1", "d#2", "d#3"]
    assert len(out[1].text.split()) == 202 and len(out[3].text.split()) == 302


# ------------------------------------------------------------------ retrieval

def test_tokenize():
    from app.rag.bm25 import tokenize

    assert tokenize("What is the Refund window?") == ["refund", "window"]


def test_vector_index(hash_embedder, chunks):
    from app.rag.index import InMemoryVectorIndex

    idx = InMemoryVectorIndex(hash_embedder)
    idx.add(chunks)
    target = next(c for c in chunks if c.doc_id == "enterprise-sso-guide")
    hits = idx.search(target.text, k=5)
    assert hits[0][0].chunk_id == target.chunk_id and hits[0][1] == pytest.approx(1.0, abs=1e-5)
    assert [s for _, s in hits] == sorted([s for _, s in hits], reverse=True)
    filtered = idx.search("refund window", k=50, tiers={"all", "pro"})
    assert filtered and all(c.tier in {"all", "pro"} for c, _ in filtered)
    assert idx.score("refund", [target.chunk_id])[target.chunk_id] == pytest.approx(
        float(hash_embedder.embed(["refund"])[0] @ hash_embedder.embed([target.text])[0]), abs=1e-5)


def test_bm25(chunks):
    from app.rag.bm25 import BM25Index

    bm = BM25Index(chunks)
    hits = bm.search("SAML single sign-on", k=3)
    assert hits[0][0].doc_id == "enterprise-sso-guide" and all(s > 0 for _, s in hits)
    assert bm.search("what is the", k=3) == []
    assert all(c.tier in {"all", "free"} for c, _ in bm.search("refund", k=20, tiers={"all", "free"}))


def test_hybrid_rrf_math(hash_embedder):
    from app.rag.retriever import build_retriever

    cs = [make_chunk("a", "alpha beta gamma"), make_chunk("b", "delta epsilon"), make_chunk("c", "alpha zeta")]
    res = build_retriever(cs, hash_embedder).search("alpha beta gamma", k=3)
    assert res[0].chunk.doc_id == "a" and res[0].rank == 1
    assert res[0].score == pytest.approx(2 / 61)
    assert res[0].vector_score == pytest.approx(1.0, abs=1e-5) and res[0].bm25_score > 0
    assert [r.rank for r in res] == list(range(1, len(res) + 1))
    assert [r.score for r in res] == sorted([r.score for r in res], reverse=True)


def test_hybrid_real_docs(hash_embedder, chunks):
    from app.rag.retriever import build_retriever

    r = build_retriever(chunks, hash_embedder)
    res = r.search("refund window pro invoice date", k=3, tier="pro")
    assert len(res) == 3 and "refunds-pro" in [x.chunk.doc_id for x in res]
    assert all(x.chunk.tier in {"all", "pro"} for x in res)
    assert [x.chunk.chunk_id for x in r.search("refund window pro invoice date", k=3, tier="pro")] == \
        [x.chunk.chunk_id for x in res]


# ------------------------------------------------------------------ confidence + evidence

def test_assess():
    from app.rag.confidence import assess

    c = make_chunk("d", "x")
    assert assess([], 0.62, 0.5).level == "low" and assess([], 0.62, 0.5).reason == "no_results"
    assert assess([scored(c, 0.7, 0.0)], 0.62, 0.5).level == "high"
    assert assess([scored(c, 0.55, 2.0)], 0.62, 0.5).reason == "medium_with_keywords"
    low = assess([scored(c, 0.55, 0.0)], 0.62, 0.5)
    assert (low.level, low.has_keyword_hit, low.top_vector) == ("low", False, 0.55)


A_TEXT = ("## Refund window\nPro customers can request a refund within 14 days of the invoice date. "
          "Requests after 14 days cannot be refunded.")
B_TEXT = "## Refund limit\nA single Pro refund can be at most $500. Refunds are processed within 5 business days."
A1 = "Pro customers can request a refund within 14 days of the invoice date."


def _results():
    return [scored(make_chunk("refunds-pro", A_TEXT, idx=0), 0.8, 2.0, 1),
            scored(make_chunk("refunds-pro", B_TEXT, idx=1), 0.7, 1.0, 2)]


def test_split_sentences_and_tokens():
    from app.rag.evidence import approx_tokens, split_sentences

    assert split_sentences(A_TEXT + "\n- Item one.\n\n1. Item two.") == [
        "Refund window", A1, "Requests after 14 days cannot be refunded.", "Item one.", "Item two."]
    assert (approx_tokens(""), approx_tokens("abcd"), approx_tokens("abcde")) == (0, 1, 2)


def test_select_evidence():
    from app.rag.evidence import approx_tokens, select_evidence

    items = select_evidence("how many days for a refund", _results())
    assert [i.eid for i in items] == ["E1", "E2", "E3", "E4", "E5", "E6"]
    assert items[0].text == "Refund window" and items[1].text == A1
    assert items[0].chunk_id == "refunds-pro#0" and items[3].chunk_id == "refunds-pro#1"
    two = select_evidence("how many days for a refund", _results(), max_items=2)
    assert [i.text for i in two] == ["Refund window", A1]
    tight = select_evidence("how many days for a refund", _results(), max_tokens=approx_tokens(A1) + 1)
    assert [(i.eid, i.text) for i in tight] == [("E1", A1)]
    fallback = select_evidence("zebra", _results())
    assert [(i.eid, i.text) for i in fallback] == [("E1", "Refund window")]
    assert select_evidence("zebra", []) == []
