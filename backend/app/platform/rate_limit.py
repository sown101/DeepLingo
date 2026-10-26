"""Process-local sliding-window limits for provider-backed learner actions.

This bounds accidental client loops and abuse within one API process. It is
not a distributed quota: multi-replica deployments need a shared limiter.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable


class SlidingWindowLimiter:
    def __init__(self, limits: dict[str, tuple[int, float]], clock: Callable[[], float] = time.monotonic):
        self._limits = limits
        self._clock = clock
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, subject: str, action: str) -> bool:
        limit, window = self._limits[action]
        now = self._clock()
        with self._lock:
            events = self._events.setdefault((subject, action), deque())
            while events and now - events[0] >= window:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            if len(self._events) > 10_000:
                self._events = {key: value for key, value in self._events.items() if value}
            return True
