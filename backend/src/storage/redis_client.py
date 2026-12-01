"""Optional Redis connection shared by the rate limiter and the response cache."""

import logging
import threading
import time
from typing import Optional

log = logging.getLogger(__name__)


def make_redis(url: str):
    """Client for ``url``, or ``None`` when Redis is not configured.

    Timeouts are short on purpose: Redis is an accelerator here, and callers
    fall back (fail open) when it is slow or down instead of stalling requests.
    """
    if not url:
        return None
    import redis

    return redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5, health_check_interval=30)


class RedisBreaker:
    """Tiny circuit breaker shared by everything that uses one Redis client.

    After a failure, callers skip Redis for ``cooldown_s`` seconds and use
    their fallback straight away, so an outage costs one socket timeout per
    cooldown instead of one per request. Warnings are logged once per trip.
    """

    def __init__(self, cooldown_s: float = 5.0, logger: logging.Logger = log):
        self.cooldown_s, self._log = cooldown_s, logger
        self._open_until = 0.0
        self._lock = threading.Lock()

    def available(self) -> bool:
        return time.monotonic() >= self._open_until

    def failed(self, what: str, exc: BaseException) -> None:
        with self._lock:
            already_open = not self.available()
            self._open_until = time.monotonic() + self.cooldown_s
        if not already_open:
            self._log.warning("%s: Redis unavailable (%s); using fallback for %.0fs",
                              what, type(exc).__name__, self.cooldown_s)


def redis_errors() -> tuple:
    """Exception types that mean "Redis unavailable" (empty tuple if redis isn't installed)."""
    try:
        import redis
    except ImportError:  # pragma: no cover
        return ()
    return (redis.RedisError, OSError)


def describe(client: Optional[object]) -> str:
    return "redis" if client is not None else "memory"
