"""Reusable sliding-window HTTP API rate limiter with standard Retry-After headers."""

from __future__ import annotations

import os
import time
from collections import defaultdict
from threading import Lock
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_DEFAULT_WINDOW_SECONDS = 60.0
_API_MAX_PER_WINDOW = int(os.getenv("DEFTLYDROP_API_RATE_LIMIT", "180"))
_PUBLIC_SHARE_MAX_PER_WINDOW = int(os.getenv("DEFTLYDROP_SHARE_INFO_RATE_LIMIT", "60"))


class SlidingWindowLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: float = _DEFAULT_WINDOW_SECONDS) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            bucket[:] = [t for t in bucket if t >= cutoff]
            if len(bucket) >= self.max_requests:
                oldest = bucket[0]
                retry_after = max(1, int(self.window_seconds - (now - oldest)) + 1)
                return False, 0, retry_after
            bucket.append(now)
            remaining = max(0, self.max_requests - len(bucket))
            if len(self._buckets) > 4096:
                self._buckets.clear()
            return True, remaining, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


api_limiter = SlidingWindowLimiter(_API_MAX_PER_WINDOW, _DEFAULT_WINDOW_SECONDS)
share_info_limiter = SlidingWindowLimiter(_PUBLIC_SHARE_MAX_PER_WINDOW, _DEFAULT_WINDOW_SECONDS)


def _client_key(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply sliding-window rate limits to /api/v1/* endpoints."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        if not path.startswith("/api/v1/"):
            return await call_next(request)

        ip = _client_key(request)
        if path.startswith("/api/v1/rooms/") and path.endswith("/share-info"):
            limiter = share_info_limiter
            bucket_key = f"share:{ip}"
        else:
            limiter = api_limiter
            bucket_key = f"api:{ip}"

        allowed, remaining, retry_after = limiter.allow(bucket_key)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry later."},
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limiter.max_requests),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(limiter.max_requests))
        response.headers.setdefault("X-RateLimit-Remaining", str(remaining))
        return response
