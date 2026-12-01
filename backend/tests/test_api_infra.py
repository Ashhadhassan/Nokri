"""
Production-infrastructure behaviour: API-key auth, rate limiting, the /rank
cache, SQL feedback storage and Prometheus metrics.

Everything runs without servers: SQLite for storage and fakeredis for Redis.
``test_api_live_backends.py`` repeats the important paths against a real
Postgres and Redis when CI provides them.
"""

import sqlite3
from contextlib import contextmanager

import fakeredis
import pytest
from fastapi.testclient import TestClient

from backend.src.api.cache import InMemoryTTLCache, rank_cache_key
from backend.src.api.ratelimit import InMemoryRateLimiter
from backend.src.api.security import ApiKeyAuth
from backend.src.config import get_settings
from backend.src.engines import EngineRegistry
from backend.src.storage.redis_client import make_redis
from backend.tests.conftest import RESUME

RANK = {"resume_text": RESUME, "top_k": 3}


@pytest.fixture
def make_client(tfidf, tmp_path, monkeypatch):
    """``with make_client(MATCHER_X="1", redis_client=...) as c:`` builds an app with that config."""

    @contextmanager
    def _make(redis_client=None, feedback_store=None, **env):
        monkeypatch.setenv("MATCHER_DATA_DIR", str(tmp_path))
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        from backend.src.api.main import create_app

        reg = EngineRegistry(engines={"tfidf": tfidf}, errors={"faiss": "not built"}, default="tfidf")
        try:
            with TestClient(create_app(reg, redis_client=redis_client, feedback_store=feedback_store)) as c:
                yield c
        finally:
            for k in env:
                monkeypatch.delenv(k)
            get_settings.cache_clear()

    return _make


# ------------------------------------------------------------------ auth
def test_auth_disabled_by_default(make_client):
    with make_client() as c:
        assert c.post("/rank", json=RANK).status_code == 200
        assert c.get("/health/ready").json()["backends"]["auth"] == "disabled"


def test_auth_enforced_when_keys_configured(make_client):
    with make_client(MATCHER_API_KEYS='["key-one", "key-two"]') as c:
        assert c.post("/rank", json=RANK).status_code == 401
        r = c.post("/rank", json=RANK, headers={"X-API-Key": "wrong"})
        assert r.status_code == 401 and r.headers["www-authenticate"] == "ApiKey"
        assert c.post("/rank", json=RANK, headers={"X-API-Key": "key-two"}).status_code == 200
        assert c.post("/parse", data={"text": "SQL"}, headers={"X-API-Key": "key-one"}).status_code == 200
        assert c.get("/engines").status_code == 401
        assert c.post("/feedback", json={"job_id": "J", "thumbs_up": True}).status_code == 401


def test_health_and_metrics_stay_public_with_auth(make_client):
    with make_client(MATCHER_API_KEYS='["secret"]') as c:
        assert c.get("/health/live").status_code == 200
        assert c.get("/health/ready").status_code == 200
        assert c.get("/metrics").status_code == 200
        assert c.get("/health/ready").json()["backends"]["auth"] == "api_key"


def test_api_key_never_logged(make_client, caplog):
    with make_client(MATCHER_API_KEYS='["super-secret-key"]') as c, caplog.at_level("INFO"):
        c.get("/engines", headers={"X-API-Key": "super-secret-key"})
        c.get("/engines", headers={"X-API-Key": "guess"})
    assert "super-secret-key" not in caplog.text and "guess" not in caplog.text


def test_api_key_auth_unit():
    auth = ApiKeyAuth(["a", " b ", ""])
    assert auth.enabled
    assert auth.identify("a") and auth.identify("b") and auth.identify(" b ")
    assert auth.identify("c") is None and auth.identify(None) is None and auth.identify("") is None
    assert auth.identify("a") != auth.identify("b") and auth.identify("a") != "a"
    assert not ApiKeyAuth([]).enabled


# ------------------------------------------------------------ rate limit
def test_rate_limit_returns_429(make_client):
    with make_client(MATCHER_RATE_LIMIT_REQUESTS="3") as c:
        remaining = [c.get("/engines").headers["x-ratelimit-remaining"] for _ in range(3)]
        assert remaining == ["2", "1", "0"]
        r = c.get("/engines")
        assert r.status_code == 429
        assert int(r.headers["retry-after"]) >= 1 and r.headers["x-ratelimit-remaining"] == "0"
        # Health checks are never throttled, so orchestrators don't kill a busy pod.
        assert c.get("/health/ready").status_code == 200
        assert "matcher_rate_limited_total 1.0" in c.get("/metrics").text


def test_rate_limit_is_per_api_key(make_client):
    with make_client(MATCHER_API_KEYS='["a", "b"]', MATCHER_RATE_LIMIT_REQUESTS="2") as c:
        for _ in range(2):
            assert c.get("/engines", headers={"X-API-Key": "a"}).status_code == 200
        assert c.get("/engines", headers={"X-API-Key": "a"}).status_code == 429
        assert c.get("/engines", headers={"X-API-Key": "b"}).status_code == 200


def test_rate_limit_disabled_with_zero(make_client):
    with make_client(MATCHER_RATE_LIMIT_REQUESTS="0") as c:
        r = c.get("/engines")
        assert r.status_code == 200 and "x-ratelimit-limit" not in r.headers
        assert c.get("/health/ready").json()["backends"]["rate_limit"] == "disabled"


def test_redis_rate_limit_shared_across_replicas(make_client):
    server = fakeredis.FakeServer()
    with make_client(redis_client=fakeredis.FakeRedis(server=server), MATCHER_RATE_LIMIT_REQUESTS="2") as a:
        assert a.get("/health/ready").json()["backends"]["rate_limit"] == "redis"
        assert a.get("/engines").status_code == 200
    with make_client(redis_client=fakeredis.FakeRedis(server=server), MATCHER_RATE_LIMIT_REQUESTS="2") as b:
        assert b.get("/engines").status_code == 200
        assert b.get("/engines").status_code == 429  # third request overall in this window


def test_unreachable_redis_degrades_gracefully(make_client, caplog):
    dead = make_redis("redis://127.0.0.1:1/0")
    with make_client(redis_client=dead, MATCHER_RATE_LIMIT_REQUESTS="3") as c, caplog.at_level("WARNING"):
        r1, r2 = c.post("/rank", json=RANK), c.post("/rank", json=RANK)
        assert r1.status_code == r2.status_code == 200
        assert r2.headers["x-cache"] == "miss"  # cache outage = miss, not an error
        assert c.get("/engines").status_code == 200
        assert c.get("/engines").status_code == 429  # per-process fallback still enforces the limit
    assert caplog.text.count("Redis unavailable") == 1  # breaker: one timeout and one warning per trip


def test_in_memory_limiter_window_rollover():
    lim = InMemoryRateLimiter(limit=2, window_s=60)
    assert [lim.hit("x", now=0).allowed for _ in range(3)] == [True, True, False]
    assert lim.hit("y", now=1).allowed
    assert lim.hit("x", now=60).allowed  # new window
    assert 0 < lim.hit("x", now=61).reset_s <= 60


# ----------------------------------------------------------------- cache
def test_rank_cache_hit(make_client):
    with make_client() as c:
        first = c.post("/rank", json=RANK)
        second = c.post("/rank", json=RANK)
        assert first.headers["x-cache"] == "miss" and second.headers["x-cache"] == "hit"
        assert first.json() == second.json()
        assert "x-ratelimit-remaining" in second.headers and "x-request-id" in second.headers
        assert c.post("/rank", json={**RANK, "top_k": 4}).headers["x-cache"] == "miss"
        assert c.post("/rank", json={**RANK, "filters": {"location": "a"}}).headers["x-cache"] == "miss"
        text = c.get("/metrics").text
        assert 'matcher_rank_cache_requests_total{result="hit"} 1.0' in text
        assert 'matcher_rank_cache_requests_total{result="miss"} 3.0' in text


def test_rank_cache_shared_via_redis(make_client):
    server = fakeredis.FakeServer()
    with make_client(redis_client=fakeredis.FakeRedis(server=server)) as a:
        assert a.post("/rank", json=RANK).headers["x-cache"] == "miss"
    client = fakeredis.FakeRedis(server=server)
    keys = client.keys("matcher:rank:*")
    assert len(keys) == 1 and RESUME.encode() not in keys[0]  # key is a hash, not the resume
    assert client.ttl(keys[0]) > 0
    with make_client(redis_client=client) as b:
        assert b.post("/rank", json=RANK).headers["x-cache"] == "hit"


def test_rank_cache_disabled(make_client):
    with make_client(MATCHER_RANK_CACHE_TTL_S="0") as c:
        c.post("/rank", json=RANK)
        assert "x-cache" not in c.post("/rank", json=RANK).headers


def test_cache_key_and_ttl_unit():
    k = rank_cache_key("r", "tfidf", 3, {"location": "x"}, "1", 10)
    assert k == rank_cache_key("r", "tfidf", 3, {"location": "x"}, "1", 10)
    assert k != rank_cache_key("r", "faiss", 3, {"location": "x"}, "1", 10)
    assert k != rank_cache_key("r", "tfidf", 3, None, "1", 10)
    assert k != rank_cache_key("r", "tfidf", 3, {"location": "x"}, "2", 10)
    cache = InMemoryTTLCache(ttl_s=60, max_entries=2)
    cache.set("a", b"1")
    cache.set("b", b"2")
    cache.get("a")
    cache.set("c", b"3")  # evicts the least recently used ("b")
    assert cache.get("b") is None and cache.get("a") == b"1" and cache.get("c") == b"3"
    expired = InMemoryTTLCache(ttl_s=-1)
    expired.set("a", b"1")
    assert expired.get("a") is None


# -------------------------------------------------------------- feedback
def test_feedback_persisted_to_sqlite(make_client, tmp_path):
    with make_client() as c:
        r = c.post("/feedback", json={"job_id": "J9", "resume_id": "alice-resume", "engine": "tfidf",
                                      "thumbs_up": False, "notes": "too senior"},
                   headers={"X-Request-ID": "req-123"})
        assert r.status_code == 200 and r.json() == {"status": "recorded", "id": 1}
        assert c.get("/health/ready").json()["backends"]["feedback"] == "sqlite"

    with sqlite3.connect(tmp_path / "logs" / "feedback.db") as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM feedback")]
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == {"id", "ts", "job_id", "resume_hash", "engine", "thumbs_up", "notes",
                        "model_version", "request_id"}
    assert (row["job_id"], row["engine"], row["thumbs_up"], row["notes"]) == ("J9", "tfidf", 0, "too senior")
    assert row["request_id"] == "req-123" and row["model_version"]
    assert "alice" not in str(row.values())

    with make_client() as c:  # survives a restart: nothing lives in process memory
        c.post("/feedback", json={"job_id": "J10", "thumbs_up": True})
        assert c.app.state.feedback_store.count() == 2


def test_feedback_honours_database_url(make_client, tmp_path):
    db = tmp_path / "custom" / "fb.sqlite"
    with make_client(MATCHER_DATABASE_URL=f"sqlite:///{db.as_posix()}") as c:
        assert c.post("/feedback", json={"job_id": "J1", "thumbs_up": True}).status_code == 200
    assert db.exists() and not (tmp_path / "logs" / "feedback.db").exists()


def test_feedback_storage_failure_is_503(make_client):
    from sqlalchemy.exc import OperationalError

    class Broken:
        backend = "broken"

        def init(self):
            pass

        def add(self, record):
            raise OperationalError("INSERT", {}, Exception("db down"))

    with make_client(feedback_store=Broken()) as c:
        r = c.post("/feedback", json={"job_id": "J1", "thumbs_up": True})
        assert r.status_code == 503 and "db down" not in r.text


# --------------------------------------------------------------- metrics
def test_metrics_exposed(make_client):
    with make_client() as c:
        c.post("/rank", json=RANK)
        c.post("/match", json={"resume_text": RESUME, "job_description": "Python"})
        c.get("/no/such/path/12345")
        r = c.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    text = r.text
    assert 'matcher_http_requests_total{method="POST",route="/rank",status="200"} 1.0' in text
    assert 'matcher_http_request_duration_seconds_count{method="POST",route="/match"} 1.0' in text
    assert 'matcher_engine_duration_seconds_count{engine="tfidf",operation="rank_jobs"} 1.0' in text
    assert 'matcher_engine_duration_seconds_count{engine="tfidf",operation="score_pair"} 1.0' in text
    assert 'matcher_model_loaded{engine="tfidf"} 1.0' in text
    assert 'matcher_model_loaded{engine="faiss"} 0.0' in text
    assert 'route="unmatched",status="404"' in text and "12345" not in text


def test_metrics_can_be_disabled(make_client):
    with make_client(MATCHER_METRICS_ENABLED="false") as c:
        assert c.get("/metrics").status_code == 404


def test_request_id_round_trip(make_client):
    with make_client() as c:
        assert c.get("/health/live", headers={"X-Request-ID": "abc"}).headers["x-request-id"] == "abc"
        for bad in ("x" * 65, "a b", "<script>"):  # replaced, so logs and the DB only get safe ids
            rid = c.get("/health/live", headers={"X-Request-ID": bad}).headers["x-request-id"]
            assert rid != bad and len(rid) == 16
