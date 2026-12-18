"""In-memory sliding-window rate limiter, keyed by client id.

For production, use LiteLLM Proxy budgets or Redis. This local limiter
makes the gateway behavior visible in the lab without extra services.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowLimiter:
    def __init__(self, requests_per_minute: int = 12) -> None:
        self.limit = max(1, int(requests_per_minute))
        self.window_seconds = 60.0
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, client_id: str) -> dict:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(client_id, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            used = len(bucket)
            if used >= self.limit:
                reset_seconds = max(0.0, self.window_seconds - (now - bucket[0]))
                return {
                    "allowed": False,
                    "limit": self.limit,
                    "used": used,
                    "remaining": 0,
                    "reset_seconds": round(reset_seconds, 1),
                    "window_seconds": int(self.window_seconds),
                }
            bucket.append(now)
            used += 1
            reset_seconds = max(0.0, self.window_seconds - (now - bucket[0]))
            return {
                "allowed": True,
                "limit": self.limit,
                "used": used,
                "remaining": max(0, self.limit - used),
                "reset_seconds": round(reset_seconds, 1),
                "window_seconds": int(self.window_seconds),
            }

    def set_limit(self, requests_per_minute: int) -> None:
        with self._lock:
            self.limit = max(1, int(requests_per_minute))

    def reset(self, client_id: str | None = None) -> None:
        with self._lock:
            if client_id is None:
                self._hits.clear()
            else:
                self._hits.pop(client_id, None)

    def snapshot(self, client_id: str) -> dict:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(client_id, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            used = len(bucket)
            reset_seconds = 0.0 if not bucket else max(0.0, self.window_seconds - (now - bucket[0]))
            return {
                "limit": self.limit,
                "used": used,
                "remaining": max(0, self.limit - used),
                "reset_seconds": round(reset_seconds, 1),
                "window_seconds": int(self.window_seconds),
            }
