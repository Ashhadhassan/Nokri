"""
FastAPI service for the Resume-to-Job Matcher.

Run:  uvicorn backend.src.api.main:app --port 8000

The process keeps no state that matters across replicas: feedback goes to a
SQL database, and rate limits and the /rank cache live in Redis when
``MATCHER_REDIS_URL`` is set. With nothing configured it falls back to SQLite
and in-process implementations, so local runs need no infrastructure.
"""

import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    Security,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.src.api.cache import build_rank_cache, rank_cache_key
from backend.src.api.models import (
    EnginesResponse,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    MatchRequest,
    RankRequest,
    RankResponse,
)
from backend.src.api.ratelimit import build_rate_limiter
from backend.src.api.security import ApiKeyAuth, api_key_header
from backend.src.api.v2 import router as v2_router
from backend.src.config import get_settings
from backend.src.engines import EngineRegistry, load_engines
from backend.src.matching.explainer import explain_match
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.observability.metrics import Metrics
from backend.src.parser.resume_parser import (
    ScannedDocumentError,
    UnsupportedDocumentError,
    parse_resume_bytes,
    parse_resume_text,
)
from backend.src.schema import MatchResult, ParsedResume, RankedJobItem
from backend.src.storage.feedback import FeedbackRecord, FeedbackStore, build_feedback_store, hash_resume_id
from backend.src.storage.redis_client import RedisBreaker, make_redis

VERSION = "1.1.0"
log = logging.getLogger("matcher.api")
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")


def create_app(registry: Optional[EngineRegistry] = None, *,
               feedback_store: Optional[FeedbackStore] = None, redis_client=None) -> FastAPI:
    """Build the app. ``feedback_store`` and ``redis_client`` are injection points for tests;
    by default they come from ``MATCHER_DATABASE_URL`` and ``MATCHER_REDIS_URL``."""
    settings = get_settings()
    metrics = Metrics()
    auth = ApiKeyAuth(settings.api_keys)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = feedback_store or build_feedback_store(settings.database_url, settings.feedback_path.parent)
        store.init()  # create_all; fails fast if the database is unreachable
        rds = redis_client if redis_client is not None else make_redis(settings.redis_url)
        app.state.feedback_store = store
        breaker = RedisBreaker()  # one breaker per client: a failure seen by either user trips both
        app.state.rate_limiter = build_rate_limiter(
            settings.rate_limit_requests, settings.rate_limit_window_s, rds, breaker=breaker)
        app.state.rank_cache = build_rank_cache(
            settings.rank_cache_ttl_s, settings.rank_cache_max_entries, rds, breaker=breaker)
        app.state.backends = {
            "feedback": getattr(store, "backend", type(store).__name__),
            "rate_limit": getattr(app.state.rate_limiter, "backend", "disabled"),
            "cache": getattr(app.state.rank_cache, "backend", "disabled"),
            "auth": "api_key" if auth.enabled else "disabled",
        }
        app.state.registry = registry or load_engines()
        metrics.set_models(app.state.registry.engines, app.state.registry.errors)
        log.info("Engines ready: %s (default=%s); backends=%s", list(app.state.registry.engines),
                 app.state.registry.default, app.state.backends)
        try:
            yield
        finally:
            if feedback_store is None:
                store.close()
            if redis_client is None and rds is not None:
                rds.close()

    app = FastAPI(
        title="Resume-to-Job Matcher API",
        description="Resume parsing, resume-job scoring, job ranking and skill-gap explanations.",
        version=VERSION,
        lifespan=lifespan,
    )
    app.state.metrics = metrics
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    max_body = settings.max_upload_bytes + 64 * 1024

    @app.middleware("http")
    async def guard_and_trace(request: Request, call_next):
        request_id = request.headers.get("x-request-id", "")
        if not _REQUEST_ID_RE.fullmatch(request_id):  # untrusted: it goes into logs and the DB
            request_id = uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        t0 = time.perf_counter()
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_body:
            response = JSONResponse(status_code=413, content={"detail": "Request body too large."})
        else:
            try:
                response = await call_next(request)
            except Exception:
                metrics.observe_request(request.method, _route_of(request), 500, time.perf_counter() - t0)
                raise
        elapsed = time.perf_counter() - t0
        route = _route_of(request)
        metrics.observe_request(request.method, route, response.status_code, elapsed)
        response.headers["x-request-id"] = request_id
        response.headers["x-process-time-ms"] = f"{elapsed * 1000:.1f}"
        log.info(json.dumps({"rid": request_id, "method": request.method, "path": request.url.path,
                             "route": route, "status": response.status_code, "ms": round(elapsed * 1000, 1)}))
        return response

    def guard(request: Request, response: Response, api_key: Optional[str] = Security(api_key_header)):
        """API-key check, then per-identity rate limit. Runs on every non-health endpoint."""
        if auth.enabled:
            key_id = auth.identify(api_key)
            if key_id is None:
                metrics.auth_failures.inc()
                raise HTTPException(status_code=401, detail="Missing or invalid API key.",
                                    headers={"WWW-Authenticate": "ApiKey"})
            identity = f"key:{key_id}"
        else:
            identity = f"ip:{request.client.host if request.client else 'unknown'}"
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is None:
            return
        result = limiter.hit(identity)
        if not result.allowed:
            metrics.rate_limited.inc()
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Retry later.",
                                headers={**result.headers(), "Retry-After": result.headers()["X-RateLimit-Reset"]})
        response.headers.update(result.headers())

    def registry_of(request: Request) -> EngineRegistry:
        reg = getattr(request.app.state, "registry", None)
        if reg is None:
            raise HTTPException(status_code=503, detail="Models are still loading.")
        return reg

    def engine_for(request: Request, name: Optional[str]):
        try:
            return registry_of(request).get(name)
        except KeyError as e:
            raise HTTPException(status_code=422, detail=str(e.args[0])) from e

    # ---------------------------------------------------------- monitoring (public)
    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    @app.get("/health/live", tags=["Monitoring"])
    def live():
        return {"status": "ok"}

    @app.get("/health/ready", response_model=HealthResponse, tags=["Monitoring"])
    @app.get("/health", response_model=HealthResponse, tags=["Monitoring"], include_in_schema=False)
    def ready(request: Request):
        reg = getattr(request.app.state, "registry", None)
        backends = getattr(request.app.state, "backends", {})
        if reg is None:
            return JSONResponse(status_code=503, content=HealthResponse(
                status="loading", engines=[], total_jobs_indexed=0, version=VERSION,
                backends=backends).model_dump())
        return HealthResponse(
            status="ok" if not reg.errors else "degraded",
            engines=list(reg.engines),
            unavailable_engines=reg.errors,
            default_engine=reg.default,
            total_jobs_indexed=reg.total_indexed,
            version=VERSION,
            backends=backends,
        )

    if settings.metrics_enabled:
        @app.get("/metrics", tags=["Monitoring"], include_in_schema=False)
        def prometheus_metrics():
            return Response(content=metrics.render(), media_type=metrics.content_type)

    api = APIRouter(dependencies=[Depends(guard)])

    @api.get("/engines", response_model=EnginesResponse, tags=["Monitoring"])
    def engines(request: Request):
        reg = registry_of(request)
        return EnginesResponse(default=reg.default, available=list(reg.engines), unavailable=reg.errors)

    # ------------------------------------------------------------- parsing
    @api.post("/parse", response_model=ParsedResume, tags=["Parsing"])
    async def parse_resume(file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None)):
        """Parse an uploaded PDF/DOCX/TXT or pasted text. Files are processed in memory only."""
        if file is not None:
            data = await file.read(settings.max_upload_bytes + 1)
            if len(data) > settings.max_upload_bytes:
                raise HTTPException(status_code=413,
                                    detail=f"File exceeds {settings.max_upload_bytes // (1024 * 1024)} MB limit.")
            if not data:
                raise HTTPException(status_code=400, detail="Uploaded file is empty.")
            try:
                return parse_resume_bytes(data, filename=file.filename or "upload")
            except ScannedDocumentError as e:  # a PDF, but with no text layer: the content is the problem
                raise HTTPException(status_code=422, detail=str(e)) from e
            except UnsupportedDocumentError as e:
                raise HTTPException(status_code=415, detail=str(e)) from e
            except Exception as e:  # corrupt PDFs/DOCX raise library-specific errors
                log.warning("parse failed: %s", type(e).__name__)
                raise HTTPException(status_code=422, detail="Could not read this document.") from e
        if text:
            if len(text) > settings.max_text_chars:
                raise HTTPException(status_code=413, detail="Text too long.")
            return parse_resume_text(text)
        raise HTTPException(status_code=400, detail="Provide either a file or text.")

    # ------------------------------------------------------------ matching
    @api.post("/match", response_model=MatchResult, tags=["Matching"])
    def match_pair(payload: MatchRequest, request: Request):
        """0-100 match score plus skill gap for one resume and one job description."""
        engine = engine_for(request, payload.model)
        with metrics.time_engine(engine.name, "score_pair"):
            score = engine.score_pair(payload.resume_text, payload.job_description)
        return explain_match(
            score=score,
            resume_skills=extract_skills_from_text(payload.resume_text),
            job_skills=extract_skills_from_text(payload.job_description),
            job_title=payload.job_title,
        )

    @api.post("/rank", response_model=RankResponse, tags=["Ranking"])
    def rank_top_jobs(payload: RankRequest, request: Request, response: Response):
        """Top-k jobs from the indexed corpus for a resume, with skill gaps.
        Identical requests are served from a short-lived cache (header ``X-Cache: hit``)."""
        reg = registry_of(request)
        engine = engine_for(request, payload.model)
        filters = payload.filters.model_dump(exclude_none=True) if payload.filters else None
        cache = getattr(request.app.state, "rank_cache", None)
        key = None
        if cache is not None:
            key = rank_cache_key(payload.resume_text, engine.name, payload.top_k, filters,
                                 VERSION, reg.total_indexed)
            cached = cache.get(key)
            if cached is not None:
                metrics.cache_requests.labels(result="hit").inc()
                return Response(content=cached, media_type="application/json",
                                headers={**response.headers, "X-Cache": "hit"})
            metrics.cache_requests.labels(result="miss").inc()

        resume_skills = extract_skills_from_text(payload.resume_text)
        with metrics.time_engine(engine.name, "rank_jobs"):
            ranked = engine.rank_jobs(payload.resume_text, top_k=payload.top_k, filters=filters)
        items = []
        for r in ranked:
            exp = explain_match(r["score"], resume_skills, r.get("skills", []), r["title"], r["company"])
            items.append(RankedJobItem(
                rank=r["rank"], job_id=r["job_id"], title=r["title"], company=r["company"],
                location=r["location"], score=r["score"], matched_skills=exp.matched_skills,
                missing_skills=exp.missing_skills, explanation=exp.explanation,
                posting_count=r.get("posting_count", 1),
            ))
        result = RankResponse(engine=engine.name, total_indexed=reg.total_indexed,
                              returned_count=len(items), jobs=items)
        if cache is not None:
            cache.set(key, result.model_dump_json().encode("utf-8"))
            response.headers["X-Cache"] = "miss"
        return result

    # ------------------------------------------------------------ feedback
    @api.post("/feedback", response_model=FeedbackResponse, tags=["Feedback"])
    def record_feedback(payload: FeedbackRequest, request: Request):
        """Store thumbs up/down feedback. Resume IDs are stored hashed, never raw text."""
        record = FeedbackRecord(
            job_id=payload.job_id,
            resume_hash=hash_resume_id(payload.resume_id),
            engine=payload.engine,
            thumbs_up=payload.thumbs_up,
            notes=payload.notes,
            model_version=VERSION,
            request_id=getattr(request.state, "request_id", None),
        )
        try:
            row_id = request.app.state.feedback_store.add(record)
        except SQLAlchemyError as e:
            log.error("feedback write failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="Feedback storage is unavailable.") from e
        metrics.feedback_records.inc()
        return FeedbackResponse(status="recorded", id=row_id)

    api.include_router(v2_router)
    app.include_router(api)
    return app


def _route_of(request: Request) -> str:
    """Route template (``/rank``), so metrics never get one label per raw URL."""
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
