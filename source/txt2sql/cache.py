"""Small thread-safe TTL + LRU cache (saves Groq quota on repeated questions)."""
from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict


class TTLCache:
    def __init__(self, maxsize: int, ttl_s: float):
        self.maxsize, self.ttl_s = maxsize, ttl_s
        self._data: OrderedDict[str, tuple[float, object]] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.maxsize > 0 and self.ttl_s > 0

    def get(self, key: str):
        if not self.enabled:
            return None
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires, value = item
            if expires < time.monotonic():
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return copy.deepcopy(value)

    def set(self, key: str, value) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._data[key] = (time.monotonic() + self.ttl_s, copy.deepcopy(value))
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
