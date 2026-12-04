"""Session storage. In memory by default; Postgres in app/session/pg.py.

Console additions: list_sessions() and recent_traces() across all sessions.
"""
from __future__ import annotations

import time
import uuid
from typing import Protocol

from app.agent.state import SessionState


class SessionStore(Protocol):
    async def create(self) -> SessionState: ...
    async def get(self, session_id: str) -> SessionState | None: ...
    async def save(self, state: SessionState) -> None: ...
    async def append_trace(self, session_id: str, trace: dict) -> None: ...
    async def list_traces(self, session_id: str) -> list[dict]: ...
    async def list_sessions(self, limit: int = 50) -> list[dict]: ...
    async def recent_traces(self, limit: int = 500, since: float | None = None) -> list[dict]: ...


def session_summary(state: SessionState, updated_at: float) -> dict:
    """What the console's session list shows for one session."""
    last = state.history[-1].text if state.history else ""
    return {
        "session_id": state.session_id,
        "created_at": state.created_at,
        "updated_at": updated_at,
        "customer_name": state.customer_name,
        "tier": state.tier,
        "verified": state.verified_customer_id is not None,
        "locked": state.locked,
        "escalated": state.escalated,
        "ticket_id": state.ticket_id,
        "turns": sum(1 for m in state.history if m.role == "user"),
        "last_message": last[:120],
        "feedback_up": sum(1 for f in state.feedback if f.get("helpful")),
        "feedback_down": sum(1 for f in state.feedback if not f.get("helpful")),
        "guard_trips": sum(state.guard_trips.values()),
        "actions_done": state.actions_done,
    }


class InMemorySessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._updated: dict[str, float] = {}
        self._traces: dict[str, list[dict]] = {}
        self._all_traces: list[dict] = []          # every trace with recorded_at, oldest first

    async def create(self) -> SessionState:
        state = SessionState(session_id=uuid.uuid4().hex, created_at=time.time())
        self._sessions[state.session_id] = state.model_copy(deep=True)
        self._updated[state.session_id] = state.created_at
        self._traces[state.session_id] = []
        return state.model_copy(deep=True)

    async def get(self, session_id: str) -> SessionState | None:
        state = self._sessions.get(session_id)
        return state.model_copy(deep=True) if state is not None else None

    async def save(self, state: SessionState) -> None:
        self._sessions[state.session_id] = state.model_copy(deep=True)
        self._updated[state.session_id] = time.time()

    async def append_trace(self, session_id: str, trace: dict) -> None:
        self._traces.setdefault(session_id, []).append(trace)
        self._all_traces.append({**trace, "recorded_at": time.time()})

    async def list_traces(self, session_id: str) -> list[dict]:
        return list(self._traces.get(session_id, []))

    async def list_sessions(self, limit: int = 50) -> list[dict]:
        ids = sorted(self._sessions, key=lambda sid: self._updated.get(sid, 0.0), reverse=True)
        return [session_summary(self._sessions[sid], self._updated.get(sid, 0.0)) for sid in ids[:limit]]

    async def recent_traces(self, limit: int = 500, since: float | None = None) -> list[dict]:
        picked = [t for t in reversed(self._all_traces) if since is None or t["recorded_at"] > since]
        return picked[:limit]
