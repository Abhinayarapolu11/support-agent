"""In-process event bus for the console's live feed.

One process only (fine for a single Render instance). Several instances would need Redis pub/sub.
"""
from __future__ import annotations

import asyncio
import contextlib
from typing import AsyncIterator


class EventBus:
    def __init__(self, max_queue: int = 100) -> None:
        self._subscribers: set[asyncio.Queue] = set()
        self._max_queue = max_queue

    def publish(self, event: dict) -> None:
        for queue in list(self._subscribers):
            if queue.full():           # a slow console tab drops its oldest event, never blocks a turn
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait(event)

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue]:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)
