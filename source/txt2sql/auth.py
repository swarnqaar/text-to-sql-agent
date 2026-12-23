"""API-key authentication and in-process sliding-window rate limiting."""
from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque


def key_is_valid(provided: str | None, valid_keys: list[str]) -> bool:
    if not provided:
        return False
    ok = False
    for key in valid_keys:  # compare against all keys: no early exit, constant-time per comparison
        ok |= hmac.compare_digest(provided.encode(), key.encode())
    return ok


class RateLimiter:
    """Per-identity sliding window. Per-process: use a gateway/Redis if you run many replicas."""

    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit, self.window_s = limit, window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, identity: str) -> float:
        """Return 0 if allowed, else seconds until the next request would be allowed."""
        if self.limit <= 0:
            return 0.0
        now = time.monotonic()
        with self._lock:
            hits = self._hits[identity]
            while hits and hits[0] <= now - self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return hits[0] + self.window_s - now
            hits.append(now)
            return 0.0
