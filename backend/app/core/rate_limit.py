"""Dependency-free, per-process sliding-window rate limiter.

Note: In-memory counters are scoped to a single Python process and are NOT
distributed across multiple Cloud Run instances. In multi-instance production
deployments, complement this limiter with Cloud Armor or reverse-proxy limits.
"""

from collections import deque
from threading import Lock
import time

from starlette.requests import Request

from app.core.exceptions import RateLimitException


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by scope and IP."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._events: dict[tuple[str, str], deque[float]] = {}

    def check(
        self,
        *,
        scope: str,
        client_key: str,
        max_attempts: int,
        window_seconds: int,
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (scope, client_key)

        with self._lock:
            bucket = self._events.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= max_attempts:
                raise RateLimitException(
                    "Too many requests. Please wait before trying again."
                )

            bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (used in automated tests)."""
        with self._lock:
            self._events.clear()


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    """Resolve client IP from the direct socket without trusting forwarding headers."""
    return request.client.host if request.client else "unknown"
