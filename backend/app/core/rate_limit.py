"""A small in-memory, per-IP rate limiter.

Good enough for a single instance. When the app runs on several instances,
swap the store for Redis so the limits are shared.
"""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status


class RateLimiter:
    def __init__(self, per_minute: int, *, sweep_interval: float = 60.0) -> None:
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._sweep_interval = sweep_interval
        self._last_sweep = time.monotonic()

    def _sweep(self, now: float) -> None:
        """Drop stale IP keys so memory stays bounded under rotating traffic (B16)."""
        empty_keys = []
        for key, window in self._hits.items():
            while window and now - window[0] > 60:
                window.popleft()
            if not window:
                empty_keys.append(key)
        for key in empty_keys:
            self._hits.pop(key, None)
        self._last_sweep = now

    def check(self, key: str) -> None:
        now = time.monotonic()
        if now - self._last_sweep >= self._sweep_interval:
            self._sweep(now)
        window = self._hits[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.per_minute:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="You are sending requests too quickly. Please slow down.",
            )
        window.append(now)

    def reset(self) -> None:
        self._hits.clear()


def limit(name: str):
    """Route dependency: `dependencies=[limit("chat")]` uses `app.state.limiters["chat"]`."""

    async def check(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        request.app.state.limiters[name].check(client)

    return Depends(check)
