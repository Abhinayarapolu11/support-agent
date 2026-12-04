"""Customer HTTP, SSE and WebSocket routes. Operator routes are in console.py."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Request, WebSocket
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect

from app.agent.machine import Agent
from app.agent.state import Confirm
from app.config import Settings
from app.events import Event, sse_encode
from app.guard.guardrails import find_card_numbers, rate_limited
from app.text.extract import extract_entities
from app.text.normalize import normalize
from app.llm.router import LLMRouter
from app.obs.bus import EventBus
from app.policy.render_docs import RenderedDoc
from app.session.store import SessionStore
from app.tools.chaos import ChaosConfig
from app.tools.registry import ToolRunner
from app.tools.store import CustomerStore
from app.voice_stt import MAX_AUDIO_BYTES, SttUnavailable, Transcriber


log = logging.getLogger(__name__)

# The chat stream carries the conversation, plain step labels, confirm cards and tickets. Traces (prompts,
# tokens, cost), raw tool calls and results, and step internals stay out of it: the console reads them from
# /api/console/* behind ADMIN_TOKEN, and the demo's trace drawer reads the visitor's own (SHOW_TRACES).
OPERATOR_ONLY_EVENTS = frozenset({"trace", "tool_call", "tool_result"})
CUSTOMER_STEP_FIELDS = ("step_id", "name", "label", "status")


def customer_view(event: Event) -> Event | None:
    """The version of an agent event a customer may see, or None to drop it."""
    if event.type in OPERATOR_ONLY_EVENTS:
        return None
    if event.type == "step":
        data = {k: event.data.get(k) for k in CUSTOMER_STEP_FIELDS}
        return event.model_copy(update={"data": data})
    return event


@dataclass
class AppContext:
    settings: Settings
    agent: Agent
    sessions: SessionStore
    store: CustomerStore
    llm: LLMRouter
    chaos: ChaosConfig
    docs: dict[str, RenderedDoc]
    db_status: str
    bus: EventBus
    tools: ToolRunner | None = None


class ConfirmBody(BaseModel):
    action_id: str
    approve: bool


class PreviewBody(BaseModel):
    text: str


class FeedbackBody(BaseModel):
    helpful: bool
    message_id: str | None = None


def _mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'*' * max(len(name) - 1, 2)}@{domain}"


def preview_entities(text: str) -> dict:
    """What the agent will pick up from a draft message, shown as chips while the customer types.
    Same code the agent runs (extract + guardrails); nothing is stored."""
    ents = extract_entities(normalize(text[:2000]))
    chips: list[dict] = []
    for inv in ents.invoice_ids:
        chips.append({"kind": "invoice", "label": "Invoice", "value": inv})
    for email in ents.emails[:1]:
        chips.append({"kind": "email", "label": "Email", "value": _mask_email(email)})
    if ents.card_last4:
        chips.append({"kind": "card", "label": "Card ending", "value": ents.card_last4})
    for plan in ents.plans[:1]:
        chips.append({"kind": "plan", "label": "Plan", "value": plan.capitalize()})
    for amount in ents.amounts[:1]:
        chips.append({"kind": "amount", "label": "Amount", "value": f"${amount}"})
    warnings = []
    if find_card_numbers(text):
        warnings.append("That looks like a full card number. I only need the last 4 digits, "
                        "and I'll remove the rest before reading it.")
    return {"chips": chips, "warnings": warnings}


class ChatBody(BaseModel):
    session_id: str
    text: str
    confirm: ConfirmBody | None = None


def make_router(ctx: AppContext) -> APIRouter:
    router = APIRouter(prefix="/api")
    stt = Transcriber(ctx.settings)

    @router.post("/sessions")
    async def create_session() -> dict:
        state = await ctx.sessions.create()
        return {"session_id": state.session_id}

    @router.get("/sessions/{session_id}")
    async def get_session(session_id: str) -> dict:
        state = await ctx.sessions.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="unknown session")
        return {
            "session_id": state.session_id,
            "verified": state.verified_customer_id is not None,
            "customer_name": state.customer_name,
            "tier": state.tier,
            "messages": [m.model_dump() for m in state.history],
        }

    @router.get("/sessions/{session_id}/traces")
    async def session_traces(session_id: str) -> list[dict]:
        """The visitor's own turns, for the drawer in the chat. Knowing the session id is the key to it."""
        if not ctx.settings.show_traces or await ctx.sessions.get(session_id) is None:
            raise HTTPException(status_code=404, detail="not found")
        return await ctx.sessions.list_traces(session_id)

    @router.post("/chat")
    async def chat(body: ChatBody) -> StreamingResponse:
        if await ctx.sessions.get(body.session_id) is None:
            raise HTTPException(status_code=404, detail="unknown session")
        confirm = None
        if body.confirm is not None:
            confirm = Confirm(action_id=body.confirm.action_id, approve=body.confirm.approve)

        async def stream():
            async for event in ctx.agent.handle_turn(body.session_id, body.text,
                                                     mode="chat", confirm=confirm):
                shown = customer_view(event)
                if shown is not None:
                    yield sse_encode(shown)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @router.post("/preview")
    async def preview(body: PreviewBody) -> dict:
        return preview_entities(body.text)

    @router.post("/sessions/{session_id}/feedback")
    async def feedback(session_id: str, body: FeedbackBody) -> dict:
        state = await ctx.sessions.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="unknown session")
        state.feedback = [f for f in state.feedback if f.get("message_id") != body.message_id or not body.message_id]
        state.feedback.append({"helpful": body.helpful, "message_id": body.message_id, "ts": time.time()})
        await ctx.sessions.save(state)
        ctx.bus.publish({"type": "feedback", "session_id": session_id, "helpful": body.helpful})
        return {"ok": True}

    @router.get("/status")
    async def status() -> dict:
        """Public system status for the /status page (no customer data)."""
        if ctx.tools is None:
            return {"overall": "operational", "components": [], "incidents": [], "updated": None}
        res = await ctx.tools.run("get_service_status", {})
        if not res.ok:
            raise HTTPException(status_code=503, detail="status unavailable")
        return res.data

    @router.get("/kb/docs")
    async def list_docs() -> list[dict]:
        return [
            {"doc_id": d.doc_id, "title": d.title, "tier": d.tier, "topic": d.topic}
            for d in ctx.docs.values()
        ]

    @router.get("/kb/docs/{doc_id}")
    async def get_doc(doc_id: str) -> dict:
        doc = ctx.docs.get(doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="unknown doc")
        return {"doc_id": doc.doc_id, "title": doc.title, "tier": doc.tier,
                "topic": doc.topic, "markdown": doc.markdown}

    @router.get("/demo/customers")
    async def demo_customers() -> list[dict]:
        return ctx.store.list_personas()

    @router.get("/health")
    async def health() -> dict:
        # Public (Render's health check). Provider and database state: /api/console/providers.
        return {"status": "ok"}

    stt_times: list[float] = []

    @router.post("/voice/transcribe")
    async def transcribe(request: Request, session_id: str) -> dict:
        """One recorded utterance (WAV) to text. 503 tells the browser to use its own recognition."""
        nonlocal stt_times
        if await ctx.sessions.get(session_id) is None:
            raise HTTPException(404, "unknown session")
        wav = b""
        async for part in request.stream():
            wav += part
            if len(wav) > MAX_AUDIO_BYTES:
                raise HTTPException(413, "audio too long")
        if not wav.startswith(b"RIFF"):
            raise HTTPException(415, "expected WAV audio")
        limited, stt_times = rate_limited(stt_times, time.time(), ctx.settings.stt_per_minute)
        if limited:
            raise HTTPException(503, "busy")
        started = time.perf_counter()
        extra = {"session_id": session_id}
        try:
            text = await stt.transcribe(wav)
            log.info("speech to text: %d words from %.1f s of audio, %.0f ms", len(text.split()),
                     len(wav) / 32_000, (time.perf_counter() - started) * 1000, extra=extra)
            return {"text": text}
        except SttUnavailable as exc:
            log.warning("speech to text unavailable: %s", exc, extra=extra)
            raise HTTPException(503, str(exc)) from exc

    @router.websocket("/voice")
    async def voice(ws: WebSocket, session_id: str) -> None:
        await ws.accept()
        if await ctx.sessions.get(session_id) is None:
            await ws.close(code=4404)
            return

        current: asyncio.Task | None = None

        async def run_turn(text: str, confirm: Confirm | None) -> None:
            async for event in ctx.agent.handle_turn(session_id, text, mode="voice", confirm=confirm):
                shown = customer_view(event)
                if shown is not None:
                    await ws.send_json(shown.model_dump())

        async def stop_current() -> None:
            nonlocal current
            if current is not None and not current.done():
                current.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await current
            current = None

        try:
            while True:
                message = await ws.receive_json()
                kind = message.get("type")
                if kind == "interrupt":
                    await stop_current()
                    continue
                if kind == "user_utterance":
                    text, confirm = str(message.get("text", "")), None
                elif kind == "confirm":
                    text = ""
                    confirm = Confirm(action_id=str(message.get("action_id", "")),
                                      approve=bool(message.get("approve", False)))
                else:
                    continue
                await stop_current()
                current = asyncio.create_task(run_turn(text, confirm))
        except WebSocketDisconnect:
            await stop_current()

    return router
