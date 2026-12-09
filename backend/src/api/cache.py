"""
Response cache for ``/rank``.

The key is a SHA-256 over (resume text, resolved engine, top_k, filters, API
version, index size, and the profile overrides ``skills_override`` /
``experience_years``, which change skill gaps and fit bands), so raw resume text is never used as, or stored in, a
key. Cached values are the serialised ``RankResponse`` (job data and skill
lists only).

Redis when configured (shared by replicas), otherwise a bounded in-process TTL
cache. Redis errors behave like a miss.
"""

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Mapping, Optional, Sequence, Tuple

from backend.src.storage.redis_client import RedisBreaker, redis_errors

log = logging.getLogger(__name__)


RESPONSE_SCHEMA = 2  # bump when the cached response shape changes (2: v2 fit info)


def rank_cache_key(resume_text: str, engine: str, top_k: int, filters: Optional[Mapping[str, Any]],
                   version: str, total_indexed: int, skills_override: Optional[Sequence[str]] = None,
                   experience_years: Optional[float] = None) -> str:
    skills = sorted(skills_override) if skills_override is not None else None
    payload = json.dumps({"r": resume_text, "e": engine, "k": top_k, "f": filters or {},
                          "v": version, "n": total_indexed, "s": skills, "y": experience_years,
                          "schema": RESPONSE_SCHEMA}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class InMemoryTTLCache:
    backend = "memory"

    def __init__(self, ttl_s: int, max_entries: int = 1024):
        self.ttl_s, self.max_entries = ttl_s, max(1, max_entries)
        self._data: "OrderedDict[str, Tuple[float, bytes]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[bytes]:
        now = time.monotonic()
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            if item[0] <= now:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return item[1]

    def set(self, key: str, value: bytes) -> None:
        with self._lock:
            self._data[key] = (time.monotonic() + self.ttl_s, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)


class RedisCache:
    backend = "redis"

    def __init__(self, client, ttl_s: int, prefix: str = "matcher:rank:", breaker: Optional[RedisBreaker] = None):
        self.client, self.ttl_s, self.prefix = client, ttl_s, prefix
        self.breaker = breaker or RedisBreaker()
        self._errors = redis_errors()

    def get(self, key: str) -> Optional[bytes]:
        if not self.breaker.available():
            return None
        try:
            return self.client.get(self.prefix + key)
        except self._errors as e:
            self.breaker.failed("rank cache (treating as miss)", e)
            return None

    def set(self, key: str, value: bytes) -> None:
        if not self.breaker.available():
            return
        try:
            self.client.set(self.prefix + key, value, ex=self.ttl_s)
        except self._errors as e:
            self.breaker.failed("rank cache (not caching)", e)


def build_rank_cache(ttl_s: int, max_entries: int, redis_client=None, breaker: Optional[RedisBreaker] = None):
    """``None`` when caching is disabled (``ttl_s <= 0``)."""
    if ttl_s <= 0:
        return None
    if redis_client is not None:
        return RedisCache(redis_client, ttl_s, breaker=breaker)
    return InMemoryTTLCache(ttl_s, max_entries)
