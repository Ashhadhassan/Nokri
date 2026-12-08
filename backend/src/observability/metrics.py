"""
Prometheus metrics.

Each app instance owns its own ``CollectorRegistry`` so ``create_app()`` can be
called repeatedly (tests) without duplicate-registration errors.

Labels are low-cardinality on purpose: ``route`` is the route *template*
(``/rank``), never the raw URL, and nothing per-user or per-key is a label.

Metrics are per process. Run one uvicorn worker per container
(``WEB_CONCURRENCY=1``, the default) and scale with replicas; Prometheus then
scrapes each replica.
"""

import time
from contextlib import contextmanager
from typing import Dict, Iterable, Mapping

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

_HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class Metrics:
    content_type = CONTENT_TYPE_LATEST

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        r = self.registry
        self.http_requests = Counter(
            "matcher_http_requests_total", "HTTP requests by route template and status.",
            ["method", "route", "status"], registry=r)
        self.http_latency = Histogram(
            "matcher_http_request_duration_seconds", "HTTP request latency by route template.",
            ["method", "route"], buckets=_HTTP_BUCKETS, registry=r)
        self.engine_latency = Histogram(
            "matcher_engine_duration_seconds", "Time spent inside a ranking engine call.",
            ["engine", "operation"], buckets=_HTTP_BUCKETS, registry=r)
        self.cache_requests = Counter(
            "matcher_rank_cache_requests_total",
            "/rank response-cache lookups. Hit rate = hit / (hit + miss).",
            ["result"], registry=r)
        self.rate_limited = Counter(
            "matcher_rate_limited_total", "Requests rejected with 429.", registry=r)
        self.auth_failures = Counter(
            "matcher_auth_failures_total", "Requests rejected with 401.", registry=r)
        self.model_loaded = Gauge(
            "matcher_model_loaded", "1 if the engine is loaded and serving, 0 otherwise.",
            ["engine"], registry=r)
        self.feedback_records = Counter(
            "matcher_feedback_recorded_total", "Feedback rows written.", registry=r)
        for result in ("hit", "miss"):  # export zeros so the hit-rate query works from the start
            self.cache_requests.labels(result=result)

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_requests.labels(method=method, route=route, status=str(status)).inc()
        self.http_latency.labels(method=method, route=route).observe(seconds)

    @contextmanager
    def time_engine(self, engine: str, operation: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.engine_latency.labels(engine=engine, operation=operation).observe(time.perf_counter() - t0)

    def set_models(self, loaded: Iterable[str], unavailable: Mapping[str, str]) -> None:
        for name in loaded:
            self.model_loaded.labels(engine=name).set(1)
        for name in unavailable:
            self.model_loaded.labels(engine=name).set(0)

    def cache_counts(self) -> Dict[str, int]:
        """/rank cache hits and misses so far (this process)."""
        return {r: int(self.registry.get_sample_value("matcher_rank_cache_requests_total", {"result": r}) or 0)
                for r in ("hit", "miss")}

    def requests_total(self) -> int:
        """HTTP requests served so far (this process), all routes and statuses."""
        return int(sum(sample.value for metric in self.http_requests.collect() for sample in metric.samples
                       if sample.name == "matcher_http_requests_total"))

    def render(self) -> bytes:
        return generate_latest(self.registry)
