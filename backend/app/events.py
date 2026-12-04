"""Event model and SSE encoding."""
from __future__ import annotations

import time
from typing import Callable, Literal

from pydantic import BaseModel

EventType = Literal[
    "turn_started", "step", "tool_call", "tool_result", "token", "stream_reset",
    "message", "confirm_request", "escalation", "speak", "trace", "error", "done",
    "receipt", "notice",
]


class Event(BaseModel):
    type: EventType
    turn_id: str
    seq: int
    ts: float
    data: dict


class EventEmitter:
    """Creates events for one turn with seq 0, 1, 2, ... and ts in milliseconds."""

    def __init__(self, turn_id: str, clock: Callable[[], float] = time.time) -> None:
        self.turn_id = turn_id
        self._clock = clock
        self._seq = 0

    def emit(self, type: EventType, **data) -> Event:
        event = Event(
            type=type,
            turn_id=self.turn_id,
            seq=self._seq,
            ts=self._clock() * 1000,
            data=data,
        )
        self._seq += 1
        return event


def sse_encode(event: Event) -> str:
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
