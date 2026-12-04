"""App factory.

Run locally:  uvicorn app.main:create_app --factory --app-dir backend --reload
The factory (not a module-level app) keeps imports cheap for tests.
"""
from __future__ import annotations

import logging
import random

import yaml

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from fastapi.staticfiles import StaticFiles

from app.agent.machine import Agent, AgentDeps
from app.api.console import make_console_router
from app.api.routes import AppContext, make_router
from app.obs import logs
from app.obs.bus import EventBus
from app.config import Settings, get_settings
from app.llm.providers import build_router
from app.policy.engine import PolicyEngine
from app.policy.loader import load_policies
from app.policy.render_docs import render_docs
from app.rag.bm25 import BM25Index
from app.rag.chunker import chunk_markdown
from app.rag.embedder import make_embedder
from app.rag.pg_index import PgVectorIndex
from app.rag.retriever import HybridRetriever, build_retriever
from app.session.pg import PgSessionStore
from app.session.store import InMemorySessionStore, SessionStore
from app.text.intent import IntentClassifier, load_intent_spec
from app.tools.chaos import ChaosConfig
from app.tools.pg_store import PgCustomerStore
from app.tools.registry import ToolContext, ToolRunner
from app.tools.store import CustomerStore

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, llm: object | None = None) -> FastAPI:
    """Build the app. `llm` (optional) replaces the router, used by the eval runner."""
    settings = settings or get_settings()
    logs.install()

    book = load_policies(settings.data_dir / "policies.yaml")
    rendered = render_docs(book)
    chunks = [chunk for doc in rendered for chunk in chunk_markdown(doc)]
    embedder = make_embedder(settings)
    embedder.embed(["ready"])              # load the model now, not during the first chat
    customers = settings.data_dir / "customers.json"
    db_status = "memory"
    if settings.database_url:
        try:
            pg_vector = PgVectorIndex(settings.database_url, embedder)
            pg_vector.reset()
            pg_vector.add(chunks)
            store: CustomerStore | PgCustomerStore = PgCustomerStore(settings.database_url, customers)
            retriever = HybridRetriever(pg_vector, BM25Index(chunks))
            sessions: SessionStore = PgSessionStore(settings.database_url)
            db_status = "ok"
            log.info("Postgres connected: customers, help articles, chats and traces are stored there")
        except Exception as exc:  # noqa: BLE001 - fall back to memory, report it on /api/health
            log.warning("Postgres unavailable, using in-memory stores: %s", exc)
            db_status = "unavailable"
    if db_status != "ok":
        store = CustomerStore.from_json(customers)
        retriever = build_retriever(chunks, embedder)
        sessions = InMemorySessionStore()

    classifier = IntentClassifier(load_intent_spec(settings.data_dir / "intents.yaml"), embedder,
                                  settings.intent_sim_threshold, settings.intent_sim_margin)

    engine = PolicyEngine(book, settings.demo_today)
    chaos = ChaosConfig()
    tools = ToolRunner(ToolContext(store=store, retriever=retriever, engine=engine, chaos=chaos,
                                   rng=random.Random(settings.chaos_seed),
                                   timeout_s=settings.tool_timeout_s, status=_load_status(settings)))
    llm = llm if llm is not None else build_router(settings, chaos=chaos)

    bus = EventBus()
    agent = Agent(AgentDeps(settings=settings, classifier=classifier, tools=tools,
                            retriever=retriever, engine=engine, llm=llm, sessions=sessions,
                            bus=bus))
    ctx = AppContext(
        settings=settings,
        agent=agent,
        sessions=sessions,
        store=store,
        llm=llm,
        chaos=chaos,
        docs={doc.doc_id: doc for doc in rendered},
        db_status=db_status,
        bus=bus,
        tools=tools,
    )

    app = FastAPI(title="NimbusDesk support agent")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(make_router(ctx))
    app.include_router(make_console_router(ctx))
    # The operator console UI (console/ built with Vite) is served by the backend itself.
    if (settings.console_dir / "index.html").exists():
        app.mount("/console", StaticFiles(directory=settings.console_dir, html=True), name="console")
    app.state.context = ctx
    return app


def _load_status(settings: Settings) -> dict:
    path = settings.data_dir / "status.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
