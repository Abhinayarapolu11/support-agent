"""Operator console API. Everything here needs console auth.

Modes:
- "token": ADMIN_TOKEN is set. Log in with it (signed httpOnly cookie) or send X-Admin-Token.
- "open":  no ADMIN_TOKEN and LLM_MODE=fake (local development only).
- "off":   ENABLE_ADMIN=false, or live mode without ADMIN_TOKEN. Every route returns 404.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import AsyncIterator, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.config import Settings
from app.obs import logs
from app.obs.metrics import summarize, summarize_sessions
from app.session.store import session_summary
from app.tools.chaos import ChaosConfig

log = logging.getLogger(__name__)

COOKIE = "console_session"
COOKIE_TTL_S = 12 * 3600
KEEPALIVE_S = 15.0
_DEV_SECRET = secrets.token_hex(16)   # signs cookies in "open" mode (per process)


def console_mode(settings: Settings) -> Literal["token", "open", "off"]:
    if not settings.enable_admin:
        return "off"
    if settings.admin_token:
        return "token"
    return "open" if settings.llm_mode == "fake" else "off"


def _secret(settings: Settings) -> bytes:
    return (settings.admin_token or _DEV_SECRET).encode()


def make_cookie(settings: Settings, now: float | None = None) -> str:
    expires = int((now if now is not None else time.time()) + COOKIE_TTL_S)
    signature = hmac.new(_secret(settings), str(expires).encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{signature}"


def cookie_valid(settings: Settings, value: str | None, now: float | None = None) -> bool:
    if not value or "." not in value:
        return False
    expires, signature = value.split(".", 1)
    if not expires.isdigit():
        return False
    expected = hmac.new(_secret(settings), expires.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected) and int(expires) > (now or time.time())


class LoginBody(BaseModel):
    token: str = ""


def make_console_router(ctx) -> APIRouter:  # ctx: app.api.routes.AppContext
    router = APIRouter(prefix="/api/console")
    settings: Settings = ctx.settings

    def require(request: Request) -> None:
        mode = console_mode(settings)
        if mode == "off":
            raise HTTPException(status_code=404, detail="console disabled")
        if mode == "open":
            return
        header = request.headers.get("x-admin-token") or ""
        if header and hmac.compare_digest(header, settings.admin_token or ""):
            return
        if cookie_valid(settings, request.cookies.get(COOKIE)):
            return
        raise HTTPException(status_code=401, detail="log in to the console")

    @router.post("/login")
    async def login(body: LoginBody, request: Request, response: Response) -> dict:
        mode = console_mode(settings)
        if mode == "off":
            raise HTTPException(status_code=404, detail="console disabled")
        if mode == "token" and not hmac.compare_digest(body.token, settings.admin_token or ""):
            raise HTTPException(status_code=401, detail="wrong token")
        https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(COOKIE, make_cookie(settings), max_age=COOKIE_TTL_S, httponly=True,
                            samesite="strict", secure=https, path="/")
        return {"ok": True, "mode": mode}

    @router.post("/logout")
    async def logout(response: Response) -> dict:
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @router.get("/me", dependencies=[Depends(require)])
    async def me() -> dict:
        return {"ok": True, "mode": console_mode(settings)}

    @router.get("/sessions", dependencies=[Depends(require)])
    async def sessions(limit: int = 50) -> list[dict]:
        return await ctx.sessions.list_sessions(limit=min(max(limit, 1), 200))

    @router.get("/sessions/{session_id}", dependencies=[Depends(require)])
    async def session_detail(session_id: str) -> dict:
        state = await ctx.sessions.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="unknown session")
        updated = state.history[-1].ts if state.history else state.created_at
        return {
            "session": session_summary(state, updated),
            "messages": [m.model_dump() for m in state.history],
            "traces": await ctx.sessions.list_traces(session_id),
        }

    @router.get("/metrics", dependencies=[Depends(require)])
    async def metrics(window: int = 3600) -> dict:
        window = min(max(window, 60), 7 * 24 * 3600)
        since = time.time() - window
        traces = await ctx.sessions.recent_traces(limit=2000, since=since)
        summary = summarize(traces)
        sessions = [s for s in await ctx.sessions.list_sessions(limit=200) if s["updated_at"] >= since]
        return {"window_s": window, **summary, **summarize_sessions(sessions, summary["cost_usd_est"])}

    @router.get("/turns", dependencies=[Depends(require)])
    async def turns(limit: int = 20) -> list[dict]:
        """Most recent turns across sessions, newest first (seeds the live feed on page load)."""
        recent = await ctx.sessions.recent_traces(limit=min(max(limit, 1), 100))
        return [{"session_id": t["session_id"], "received_at": t["recorded_at"],
                 "trace": {k: v for k, v in t.items() if k != "recorded_at"}} for t in recent]

    @router.get("/tickets", dependencies=[Depends(require)])
    async def tickets() -> list[dict]:
        return [t.model_dump() for t in reversed(ctx.store.tickets)]

    @router.get("/logs", dependencies=[Depends(require)])
    async def log_lines(after: int = 0) -> list[dict]:
        return logs.BUFFER.after(after)

    @router.post("/reset-demo", dependencies=[Depends(require)])
    async def reset_demo() -> dict:
        """Undo every refund, cancellation and plan change made in the demo, and delete its tickets."""
        ctx.store.reset()
        log.info("demo data reset from the console")
        return {"ok": True}

    @router.get("/providers", dependencies=[Depends(require)])
    async def providers() -> list[dict]:
        return ctx.llm.status()

    @router.get("/health", dependencies=[Depends(require)])
    async def health() -> dict:
        return {"status": "ok", "llm": ctx.llm.status(), "db": ctx.db_status}

    @router.get("/chaos", dependencies=[Depends(require)])
    async def get_chaos() -> dict:
        return ctx.chaos.model_dump()

    @router.post("/chaos", dependencies=[Depends(require)])
    async def set_chaos(body: ChaosConfig) -> dict:
        for name in ChaosConfig.model_fields:
            setattr(ctx.chaos, name, getattr(body, name))
        return ctx.chaos.model_dump()

    @router.get("/stream", dependencies=[Depends(require)])
    async def stream() -> StreamingResponse:
        async def events() -> AsyncIterator[str]:
            async with ctx.bus.subscribe() as queue:
                yield ": connected\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_S)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return router
