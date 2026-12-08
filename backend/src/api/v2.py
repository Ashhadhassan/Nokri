"""
v2 endpoints: job explorer, insights, resume review and admin stats.

Mounted inside the guarded router in main.py, so API-key auth and rate limits
apply. Shapes are fixed by backend/src/api/v2_models.py.

Phase 0 ships stubs (501) so the OpenAPI contract exists; Track A implements them.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from backend.src.api.v2_models import (
    AdminStats,
    GapRequest,
    GapResponse,
    JobDetail,
    JobSearchResponse,
    ReviewRequest,
    ReviewResponse,
)

router = APIRouter()


def _todo() -> HTTPException:
    return HTTPException(status_code=501, detail="Not implemented yet (v2 Track A).")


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
    """Browse and filter the indexed (deduplicated) jobs, with facet counts for the filter panel."""
    raise _todo()


@router.get("/jobs/{job_id}", response_model=JobDetail, tags=["Jobs"])
def job_detail(job_id: str, request: Request):
    """One job with its full description and the character spans of each recognised skill."""
    raise _todo()


@router.post("/insights/gaps", response_model=GapResponse, tags=["Insights"])
def skill_gaps(payload: GapRequest, request: Request):
    """Missing skills aggregated over the resume's top-N jobs, ranked by how many jobs each would unlock."""
    raise _todo()


@router.post("/resume/review", response_model=ReviewResponse, tags=["Insights"])
def review_resume(payload: ReviewRequest):
    """Rule-based resume health check (contact info, sections, quantified achievements, length)."""
    raise _todo()


@router.get("/admin/stats", response_model=AdminStats, tags=["Admin"])
def admin_stats(request: Request):
    """Feedback, cache and traffic statistics plus the latest benchmark results."""
    raise _todo()
