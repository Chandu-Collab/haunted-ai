"""A small in-memory, per-IP rate limiter.

Good enough for a single instance. When the app runs on several instances,
swap the store for Redis so the limits are shared.
"""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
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
