"""
Fixed-window rate limiting per client identity (API key, or client IP when
auth is disabled).

Fixed window rather than sliding: one atomic ``INCR`` + ``EXPIRE`` per request,
no Lua and no sorted sets. The trade-off is that a client can burst up to 2x
the limit across a window boundary, which is fine for abuse protection.

With Redis the count is shared by every replica. Without it each process keeps
its own count, which is correct for a single local process. If Redis errors,
the Redis limiter falls back to a per-process count until Redis is back: an
outage loosens the limit (by the number of replicas) but never takes the API
down and never turns limiting off entirely.
"""

import logging
import threading
import time
from typing import Dict, NamedTuple, Optional, Tuple

from backend.src.storage.redis_client import RedisBreaker, redis_errors

log = logging.getLogger(__name__)


class RateLimitResult(NamedTuple):
    allowed: bool
    limit: int
    remaining: int
    reset_s: float  # seconds until the current window ends

    def headers(self) -> Dict[str, str]:
        return {"X-RateLimit-Limit": str(self.limit), "X-RateLimit-Remaining": str(self.remaining),
                "X-RateLimit-Reset": str(max(1, int(self.reset_s + 0.999)))}


def _window(window_s: int, now: float) -> Tuple[int, float]:
    return int(now // window_s), window_s - (now % window_s)


class InMemoryRateLimiter:
    backend = "memory"

    def __init__(self, limit: int, window_s: int):
        self.limit, self.window_s = limit, window_s
        self._counts: Dict[Tuple[str, int], int] = {}
        self._lock = threading.Lock()

    def hit(self, identity: str, now: Optional[float] = None) -> RateLimitResult:
        win, reset = _window(self.window_s, time.time() if now is None else now)
        with self._lock:
            n = self._counts.get((identity, win), 0) + 1
            self._counts[(identity, win)] = n
            if len(self._counts) > 10_000:  # drop finished windows
                self._counts = {k: v for k, v in self._counts.items() if k[1] >= win}
        return RateLimitResult(n <= self.limit, self.limit, max(0, self.limit - n), reset)


class RedisRateLimiter:
    backend = "redis"

    def __init__(self, client, limit: int, window_s: int, prefix: str = "matcher:rl:",
                 breaker: Optional[RedisBreaker] = None):
        self.client, self.limit, self.window_s, self.prefix = client, limit, window_s, prefix
        self.breaker = breaker or RedisBreaker()
        self.fallback = InMemoryRateLimiter(limit, window_s)
        self._errors = redis_errors()

    def hit(self, identity: str, now: Optional[float] = None) -> RateLimitResult:
        win, reset = _window(self.window_s, time.time() if now is None else now)
        key = f"{self.prefix}{identity}:{win}"
        if not self.breaker.available():
            return self.fallback.hit(identity, now)
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expire(key, self.window_s + 1)
            n = int(pipe.execute()[0])
        except self._errors as e:
            self.breaker.failed("rate limiter (per-process fallback)", e)
            return self.fallback.hit(identity, now)
        return RateLimitResult(n <= self.limit, self.limit, max(0, self.limit - n), reset)


def build_rate_limiter(limit: int, window_s: int, redis_client=None, breaker: Optional[RedisBreaker] = None):
    """``None`` when rate limiting is disabled (``limit <= 0``)."""
    if limit <= 0 or window_s <= 0:
        return None
    if redis_client is not None:
        return RedisRateLimiter(redis_client, limit, window_s, breaker=breaker)
    return InMemoryRateLimiter(limit, window_s)
