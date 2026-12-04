"""Shared fixtures."""
from __future__ import annotations

import asyncio
import os
import random
import sys
from datetime import date

import pytest

from helpers import DATA, Harness, default_fake_retriever

TODAY = date(2026, 12, 1)

# psycopg's async mode cannot use Windows' default (Proactor) loop. Linux (Render, Docker) is unaffected.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Keep the developer's shell or .env from changing test behaviour."""
    for name in ("LLM_MODE", "EMBEDDER", "DATABASE_URL", "GROQ_API_KEY", "GEMINI_API_KEY",
                 "OPENROUTER_API_KEY", "ENABLE_ADMIN", "TOOL_TIMEOUT_S"):
        if name in os.environ and name != "DATABASE_URL":
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def test_settings():
    from app.config import Settings

    def _make(**overrides):
        base = dict(_env_file=None, llm_mode="fake", embedder="hash", database_url=None)
        base.update(overrides)
        return Settings(**base)

    return _make


@pytest.fixture(scope="session")
def book():
    from app.policy.loader import load_policies

    return load_policies(DATA / "policies.yaml")


@pytest.fixture(scope="session")
def rendered_docs(book):
    from app.policy.render_docs import render_docs

    return render_docs(book)


@pytest.fixture(scope="session")
def chunks(rendered_docs):
    from app.rag.chunker import chunk_markdown

    out = []
    for doc in rendered_docs:
        out.extend(chunk_markdown(doc))
    return out


@pytest.fixture
def hash_embedder():
    from app.rag.embedder import HashEmbedder

    return HashEmbedder()


@pytest.fixture
def store():
    from app.tools.store import CustomerStore

    return CustomerStore.from_json(DATA / "customers.json")


@pytest.fixture
def engine(book):
    from app.policy.engine import PolicyEngine

    return PolicyEngine(book, TODAY)


@pytest.fixture(scope="session")
def intent_spec():
    from app.text.intent import load_intent_spec

    return load_intent_spec(DATA / "intents.yaml")


@pytest.fixture
def classifier(intent_spec, hash_embedder):
    from app.text.intent import IntentClassifier

    return IntentClassifier(intent_spec, hash_embedder)


@pytest.fixture
def make_runner(store, engine):
    from app.tools.chaos import ChaosConfig
    from app.tools.registry import ToolContext, ToolRunner

    def _make(*, retriever=None, chaos=None, timeout_s: float = 0.5):
        ctx = ToolContext(store=store, retriever=retriever or default_fake_retriever(),
                          engine=engine, chaos=chaos or ChaosConfig(), rng=random.Random(7),
                          timeout_s=timeout_s)
        return ToolRunner(ctx)

    return _make


@pytest.fixture
def make_agent(book, intent_spec, test_settings):
    """Builds a fully wired Agent with a ScriptedLLM and a FakeRetriever."""
    from app.agent.machine import Agent, AgentDeps
    from app.llm.fake import ScriptedLLM
    from app.llm.pricing import ModelPrice
    from app.llm.router import LLMRouter, ProviderSlot
    from app.policy.engine import PolicyEngine
    from app.rag.embedder import HashEmbedder
    from app.session.store import InMemorySessionStore
    from app.text.intent import IntentClassifier
    from app.tools.chaos import ChaosConfig
    from app.tools.registry import ToolContext, ToolRunner
    from app.tools.store import CustomerStore

    def _make(responses=None, *, retriever=None, token_delay_s: float = 0.0, tool_timeout_s=0.5,
              **settings_overrides) -> Harness:
        settings = test_settings(**settings_overrides)
        store = CustomerStore.from_json(DATA / "customers.json")
        engine = PolicyEngine(book, TODAY)
        retriever = retriever or default_fake_retriever()
        chaos = ChaosConfig()
        runner = ToolRunner(ToolContext(store=store, retriever=retriever, engine=engine,
                                        chaos=chaos, rng=random.Random(7),
                                        timeout_s=tool_timeout_s))
        llm = ScriptedLLM(list(responses or []), token_delay_s=token_delay_s)
        router = LLMRouter([ProviderSlot(provider=llm, limiter=None,
                                         price=ModelPrice(0.10, 0.50, True))], chaos=chaos)
        sessions = InMemorySessionStore()
        classifier = IntentClassifier(intent_spec, HashEmbedder())
        deps = AgentDeps(settings=settings, classifier=classifier, tools=runner,
                         retriever=retriever, engine=engine, llm=router, sessions=sessions)
        return Harness(agent=Agent(deps), sessions=sessions, store=store, llm=llm, chaos=chaos,
                       retriever=retriever, runner=runner, settings=settings)

    return _make
