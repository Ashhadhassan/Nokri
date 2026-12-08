"""
v2 endpoints: job explorer, insights, resume review and admin stats.

Mounted inside the guarded router in main.py, so API-key auth and rate limits
apply. Shapes are fixed by backend/src/api/v2_models.py.
"""

import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from backend.src.api.scoring import build_profile, rank_with_fit
from backend.src.api.scoring import skill_gaps as aggregate_gaps
from backend.src.api.v2_models import (
    AdminStats,
    EngineFeedback,
    FacetCount,
    GapRequest,
    GapResponse,
    JobDetail,
    JobSearchResponse,
    JobSummary,
    ReviewCheck,
    ReviewRequest,
    ReviewResponse,
    SkillGap,
    SkillSpan,
)
from backend.src.config import PROJECT_ROOT
from backend.src.matching.review import review_resume as run_review
from backend.src.nlp.skill_extractor import get_skill_extractor
from backend.src.ranking.catalog import JobCatalog, catalog_for

router = APIRouter()
log = logging.getLogger(__name__)

BENCHMARKS_PATH = PROJECT_ROOT / "docs" / "benchmark_results.json"


def _registry(request: Request):
    reg = getattr(request.app.state, "registry", None)
    if reg is None:
        raise HTTPException(status_code=503, detail="Models are still loading.")
    return reg


def _catalog(request: Request) -> JobCatalog:
    reg = _registry(request)
    tfidf = reg.engines.get("tfidf")
    if tfidf is None:
        raise HTTPException(status_code=503, detail="No job index is loaded.")
    return catalog_for(tfidf.meta)


def _summary(row: dict) -> dict:
    return {
        "job_id": row["job_id"], "title": row["title"], "role": row.get("role") or None,
        "company": row.get("company") or None, "location": row.get("location") or None,
        "experience": row.get("experience") or None, "skills": list(row.get("skills") or []),
        "posting_count": int(row.get("posting_count", 1)),
    }


@router.get("/jobs", response_model=JobSearchResponse, tags=["Jobs"])
def search_jobs(
    request: Request,
    q: Optional[str] = Query(None, max_length=200, description="Free text over title, role, company and skills"),
    location: Optional[str] = Query(None, max_length=100),
    company: Optional[str] = Query(None, max_length=100),
    role: Optional[str] = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """Browse and filter the indexed (deduplicated) jobs, with facet counts for the filter panel.

    ``q`` matches case-insensitively; every word must appear in the title, role,
    company or skills. ``location`` / ``company`` / ``role`` are substring filters.
    Facets (top 20 each) are computed over the filtered set; the location facet is
    the country (last comma-separated part)."""
    res = _catalog(request).search(q=q, location=location, company=company, role=role,
                                   page=page, page_size=page_size)
    return JobSearchResponse(
        total=res["total"], page=page, page_size=page_size,
        items=[JobSummary(**_summary(r)) for r in res["rows"].to_dict(orient="records")],
        facets={k: [FacetCount(value=v, count=c) for v, c in vals] for k, vals in res["facets"].items()},
    )


@router.get("/jobs/{job_id}", response_model=JobDetail, tags=["Jobs"])
def job_detail(job_id: str, request: Request):
    """One job with its full description and the character spans of each recognised skill.
    Any posting id works, including postings collapsed into a distinct job as duplicates."""
    cat = _catalog(request)
    row = cat.resolve(job_id) if len(job_id) <= 100 else None
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    description = cat.description(row)
    if description is None:
        raise HTTPException(status_code=503, detail="Job descriptions are not available on this server.")
    job = _summary(cat.row(row))
    allowed = set(job["skills"])  # spans agree with the job's skill list
    spans = [SkillSpan(skill=s, start=a, end=b)
             for s, a, b in get_skill_extractor().skill_spans(description) if s in allowed and b > a]
    return JobDetail(**job, description=description, skill_spans=spans)


@router.post("/insights/gaps", response_model=GapResponse, tags=["Insights"])
def skill_gaps(payload: GapRequest, request: Request):
    """Missing skills aggregated over the resume's top-N jobs, ranked by how many jobs each would unlock.

    ``unlocks`` counts jobs whose fit band would rise if that one skill were added
    (bands recomputed from the score components; the engine runs once)."""
    reg = _registry(request)
    try:
        engine = reg.get(payload.model)
    except KeyError as e:
        raise HTTPException(status_code=422, detail=str(e.args[0])) from e
    profile = build_profile(payload.resume_text, payload.skills_override, payload.experience_years)
    metrics = request.app.state.metrics
    with metrics.time_engine(engine.name, "rank_jobs"):
        scored = rank_with_fit(reg, engine, profile, payload.top_n)
    return GapResponse(analyzed_jobs=len(scored), current_skills=profile.skills,
                       gaps=[SkillGap(**g) for g in aggregate_gaps(scored)])


@router.post("/resume/review", response_model=ReviewResponse, tags=["Insights"])
def review_resume(payload: ReviewRequest):
    """Rule-based resume health check (contact info, sections, quantified achievements, length,
    recognised skills, weak openings). Deterministic; the text is not stored."""
    score, checks = run_review(payload.resume_text)
    return ReviewResponse(score=score, checks=[ReviewCheck(id=c.id, status=c.status, title=c.title,
                                                           detail=c.detail) for c in checks])


def _require_admin(request: Request) -> None:
    """Admin keys configured: the request's X-API-Key must be one of them.
    None configured: open only when general auth is off (local development)."""
    admin_auth = request.app.state.admin_auth
    key = request.headers.get("x-api-key")
    if admin_auth.enabled:
        if admin_auth.identify(key) is None:
            raise HTTPException(status_code=403, detail="Admin API key required.")
    elif request.app.state.auth.enabled:
        raise HTTPException(status_code=403, detail="Admin access is not configured (set MATCHER_ADMIN_API_KEYS).")


def _benchmarks() -> Optional[dict]:
    try:
        return json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@router.get("/admin/stats", response_model=AdminStats, tags=["Admin"])
def admin_stats(request: Request):
    """Feedback, cache and traffic statistics plus the latest benchmark results.
    Requires an admin key (``MATCHER_ADMIN_API_KEYS``) unless auth is disabled."""
    _require_admin(request)
    state = request.app.state
    try:
        fb = state.feedback_store.stats(days=7)
    except SQLAlchemyError as e:
        log.error("feedback stats failed: %s", type(e).__name__)
        raise HTTPException(status_code=503, detail="Feedback storage is unavailable.") from e
    cache = state.metrics.cache_counts()
    reg = getattr(state, "registry", None)
    return AdminStats(
        feedback_total=fb.total,
        thumbs_up_rate=round(fb.up_rate, 4) if fb.up_rate is not None else None,
        feedback_by_engine={e: EngineFeedback(total=n, up_rate=round(u / n, 4) if n else None)
                            for e, (n, u) in sorted(fb.by_engine.items())},
        feedback_last_7d=[FacetCount(value=d, count=c) for d, c in fb.per_day],
        rank_cache_hits=cache["hit"],
        rank_cache_misses=cache["miss"],
        requests_total=state.metrics.requests_total(),
        uptime_s=round(time.time() - state.started_at, 1),
        engines=list(reg.engines) if reg is not None else [],
        total_jobs_indexed=reg.total_indexed if reg is not None else 0,
        benchmarks=_benchmarks(),
    )
