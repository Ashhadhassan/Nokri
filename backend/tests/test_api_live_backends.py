"""
The same storage, rate-limit and cache paths against a real Postgres and
Redis. Skipped unless CI (or you) point these at running servers:

    MATCHER_TEST_DATABASE_URL=postgresql+psycopg://matcher:matcher@localhost:5432/matcher_test
    MATCHER_TEST_REDIS_URL=redis://localhost:6379/15

Use a throwaway database and Redis DB: the tests write to them. CI also sets
MATCHER_TEST_REQUIRE_LIVE=1 so a missing server fails the run instead of
skipping quietly.
"""

import os
import uuid
from datetime import timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from backend.src.api.cache import RedisCache
from backend.src.api.ratelimit import RedisRateLimiter
from backend.src.config import get_settings
from backend.src.engines import EngineRegistry
from backend.src.storage.feedback import FeedbackRecord, SQLFeedbackStore
from backend.src.storage.redis_client import make_redis
from backend.tests.conftest import RESUME

DB_URL = os.environ.get("MATCHER_TEST_DATABASE_URL", "")
REDIS_URL = os.environ.get("MATCHER_TEST_REDIS_URL", "")
REQUIRE = os.environ.get("MATCHER_TEST_REQUIRE_LIVE") == "1"
needs_db = pytest.mark.skipif(not (DB_URL or REQUIRE), reason="MATCHER_TEST_DATABASE_URL not set")
needs_redis = pytest.mark.skipif(not (REDIS_URL or REQUIRE), reason="MATCHER_TEST_REDIS_URL not set")


@needs_db
def test_sql_store_roundtrip():
    store = SQLFeedbackStore(DB_URL)
    store.init()
    store.init()  # create_all is idempotent: safe on every start-up and every replica
    assert store.ping()
    before = store.count()
    job = f"J-{uuid.uuid4().hex[:8]}"
    row_id = store.add(FeedbackRecord(job_id=job, resume_hash="abc123", thumbs_up=True, engine="tfidf",
                                      notes="n", model_version="1.1.0", request_id="rid"))
    assert store.count() == before + 1
    latest = store.recent(1)[0]
    assert (latest.id, latest.job_id, latest.thumbs_up) == (row_id, job, True)
    assert latest.ts.tzinfo is not None and latest.ts.utcoffset() == timezone.utc.utcoffset(None)
    store.close()


@needs_redis
def test_redis_limiter_and_cache():
    client = make_redis(REDIS_URL)
    prefix = f"matcher-test:{uuid.uuid4().hex[:8]}:"
    a = RedisRateLimiter(client, limit=2, window_s=60, prefix=prefix)
    b = RedisRateLimiter(make_redis(REDIS_URL), limit=2, window_s=60, prefix=prefix)  # a second replica
    assert a.hit("k", now=1000).allowed and b.hit("k", now=1000).allowed
    assert not a.hit("k", now=1000).allowed
    assert 0 < client.ttl(f"{prefix}k:{1000 // 60}") <= 61

    cache = RedisCache(client, ttl_s=30, prefix=prefix)
    assert cache.get("x") is None
    cache.set("x", b"{}")
    assert cache.get("x") == b"{}" and 0 < client.ttl(prefix + "x") <= 30
    client.delete(*client.keys(prefix + "*"))


@needs_db
@needs_redis
def test_app_wired_from_env(tfidf, tmp_path, monkeypatch):
    monkeypatch.setenv("MATCHER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MATCHER_DATABASE_URL", DB_URL)
    monkeypatch.setenv("MATCHER_REDIS_URL", REDIS_URL)
    monkeypatch.setenv("MATCHER_API_KEYS", '["ci-key"]')
    get_settings.cache_clear()
    from backend.src.api.main import create_app

    reg = EngineRegistry(engines={"tfidf": tfidf}, default="tfidf")
    headers = {"X-API-Key": "ci-key"}
    body = {"resume_text": f"{RESUME} {uuid.uuid4().hex}", "top_k": 3}  # unique so the cache starts cold
    try:
        with TestClient(create_app(reg)) as c:
            assert c.get("/health/ready").json()["backends"] == {
                "feedback": make_url(DB_URL).get_backend_name(), "rate_limit": "redis", "cache": "redis", "auth": "api_key"}
            assert c.post("/rank", json=body).status_code == 401
            assert c.post("/rank", json=body, headers=headers).headers["x-cache"] == "miss"
            assert c.post("/rank", json=body, headers=headers).headers["x-cache"] == "hit"
            r = c.post("/feedback", json={"job_id": "J-live", "resume_id": "bob", "thumbs_up": True},
                       headers=headers)
            assert r.status_code == 200
            row = c.app.state.feedback_store.recent(1)[0]
            assert row.id == r.json()["id"] and row.resume_hash != "bob"
    finally:
        get_settings.cache_clear()
    assert not (tmp_path / "logs" / "feedback.db").exists()  # nothing fell back to SQLite
