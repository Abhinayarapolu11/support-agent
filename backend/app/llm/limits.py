"""Client-side rate limiter and circuit breaker."""
from __future__ import annotations

import math
import time
from collections import deque
from typing import Callable, Literal

WINDOW_S = 60.0


class RateLimiter:
    """Sliding 60-second window of requests and tokens."""

    def __init__(self, rpm: int, tpm: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.rpm = rpm
        self.tpm = tpm
        self._clock = clock
        self._entries: deque[tuple[float, int]] = deque()

    def _prune(self, now: float) -> None:
        while self._entries and now - self._entries[0][0] >= WINDOW_S:
            self._entries.popleft()

    def can_afford(self, tokens: int) -> bool:
        now = self._clock()
        self._prune(now)
        used = sum(n for _, n in self._entries)
        return len(self._entries) < self.rpm and used + tokens <= self.tpm

    def wait_time(self, tokens: int) -> float:
        if tokens > self.tpm:
            return math.inf
        now = self._clock()
        self._prune(now)
        if self.can_afford(tokens):
            return 0.0
        count = len(self._entries)
        used = sum(n for _, n in self._entries)
        for ts, n in self._entries:
            count -= 1
            used -= n
            if count < self.rpm and used + tokens <= self.tpm:
                return max(0.0, ts + WINDOW_S - now)
        return math.inf

    def record(self, tokens: int) -> None:
        self._entries.append((self._clock(), tokens))


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, reset_after_s: float = 30.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._threshold = failure_threshold
        self._reset_after = reset_after_s
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._probe_out = False

    @property
    def state(self) -> Literal["closed", "open", "half_open"]:
        if self._opened_at is None:
            return "closed"
        if self._clock() - self._opened_at >= self._reset_after:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        state = self.state
        if state == "closed":
            return True
        if state == "open":
            return False
        if not self._probe_out:
            self._probe_out = True
            return True
        return False

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._probe_out = False

    def record_failure(self) -> None:
        if self.state == "half_open":
            self._opened_at = self._clock()
            self._probe_out = False
            return
        self._failures += 1
        if self._failures >= self._threshold and self._opened_at is None:
            self._opened_at = self._clock()
