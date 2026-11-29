"""
FastAPI service for the Resume-to-Job Matcher.

Run:  uvicorn backend.src.api.main:app --port 8000
"""

import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.src.api.models import (
    EnginesResponse,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    MatchRequest,
    RankRequest,
    RankResponse,
)
from backend.src.config import get_settings
from backend.src.engines import EngineRegistry, load_engines
from backend.src.matching.explainer import explain_match
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.parser.resume_parser import UnsupportedDocumentError, parse_resume_bytes, parse_resume_text
from backend.src.schema import MatchResult, ParsedResume, RankedJobItem

VERSION = "1.1.0"
log = logging.getLogger("matcher.api")
_feedback_lock = threading.Lock()


def create_app(registry: Optional[EngineRegistry] = None) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.registry = registry or load_engines()
        log.info("Engines ready: %s (default=%s)", list(app.state.registry.engines), app.state.registry.default)
        yield

    app = FastAPI(
        title="Resume-to-Job Matcher API",
        description="Resume parsing, resume-job scoring, job ranking and skill-gap explanations.",
        version=VERSION,
        lifespan=lifespan,
    )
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
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_body:
            return JSONResponse(status_code=413, content={"detail": "Request body too large."})
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - t0) * 1000
        response.headers["x-request-id"] = request_id
        response.headers["x-process-time-ms"] = f"{elapsed:.1f}"
        log.info(json.dumps({"rid": request_id, "method": request.method, "path": request.url.path,
                             "status": response.status_code, "ms": round(elapsed, 1)}))
        return response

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

    # ---------------------------------------------------------- monitoring
    @app.get("/health/live", tags=["Monitoring"])
    def live():
        return {"status": "ok"}

    @app.get("/health/ready", response_model=HealthResponse, tags=["Monitoring"])
    @app.get("/health", response_model=HealthResponse, tags=["Monitoring"], include_in_schema=False)
    def ready(request: Request):
        reg = getattr(request.app.state, "registry", None)
        if reg is None:
            return JSONResponse(status_code=503, content=HealthResponse(
                status="loading", engines=[], total_jobs_indexed=0, version=VERSION).model_dump())
        return HealthResponse(
            status="ok" if not reg.errors else "degraded",
            engines=list(reg.engines),
            unavailable_engines=reg.errors,
            default_engine=reg.default,
            total_jobs_indexed=reg.total_indexed,
            version=VERSION,
        )

    @app.get("/engines", response_model=EnginesResponse, tags=["Monitoring"])
    def engines(request: Request):
        reg = registry_of(request)
        return EnginesResponse(default=reg.default, available=list(reg.engines), unavailable=reg.errors)

    # ------------------------------------------------------------- parsing
    @app.post("/parse", response_model=ParsedResume, tags=["Parsing"])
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
    @app.post("/match", response_model=MatchResult, tags=["Matching"])
    def match_pair(payload: MatchRequest, request: Request):
        """0-100 match score plus skill gap for one resume and one job description."""
        engine = engine_for(request, payload.model)
        score = engine.score_pair(payload.resume_text, payload.job_description)
        return explain_match(
            score=score,
            resume_skills=extract_skills_from_text(payload.resume_text),
            job_skills=extract_skills_from_text(payload.job_description),
            job_title=payload.job_title,
        )

    @app.post("/rank", response_model=RankResponse, tags=["Ranking"])
    def rank_top_jobs(payload: RankRequest, request: Request):
        """Top-k jobs from the indexed corpus for a resume, with skill gaps."""
        reg = registry_of(request)
        engine = engine_for(request, payload.model)
        filters = payload.filters.model_dump(exclude_none=True) if payload.filters else None
        resume_skills = extract_skills_from_text(payload.resume_text)
        items = []
        for r in engine.rank_jobs(payload.resume_text, top_k=payload.top_k, filters=filters):
            exp = explain_match(r["score"], resume_skills, r.get("skills", []), r["title"], r["company"])
            items.append(RankedJobItem(
                rank=r["rank"], job_id=r["job_id"], title=r["title"], company=r["company"],
                location=r["location"], score=r["score"], matched_skills=exp.matched_skills,
                missing_skills=exp.missing_skills, explanation=exp.explanation,
                posting_count=r.get("posting_count", 1),
            ))
        return RankResponse(engine=engine.name, total_indexed=reg.total_indexed,
                            returned_count=len(items), jobs=items)

    # ------------------------------------------------------------ feedback
    @app.post("/feedback", response_model=FeedbackResponse, tags=["Feedback"])
    def record_feedback(payload: FeedbackRequest):
        """Append thumbs up/down feedback. Resume IDs are stored hashed, never raw text."""
        record = payload.model_dump()
        record["resume_id"] = hashlib.sha256((payload.resume_id or "").encode()).hexdigest()[:16]
        record["ts"] = datetime.now(timezone.utc).isoformat()
        path = settings.feedback_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with _feedback_lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        return FeedbackResponse(status="recorded")

    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
