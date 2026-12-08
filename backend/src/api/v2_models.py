"""
v2 API contract (frozen at the end of Phase 0 of docs/V2_PLAN.md).

The web app's typed client and mock server are generated from the OpenAPI spec
built from these models, so changing a field here breaks the UI tracks: change
it only together with web/src/api and web/src/mocks/fixtures.
"""

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from backend.src.config import get_settings
from backend.src.schema import (  # noqa: F401  (re-exported: part of the contract)
    ExperienceFit,
    ExperienceStatus,
    FitBand,
    FitInfo,
    ScoreComponents,
)

_MAX_TEXT = get_settings().max_text_chars

CheckStatus = Literal["pass", "warn", "fail"]


# ----------------------------------------------------------------- profile input
class ProfileOverrides(BaseModel):
    """Optional user corrections applied on top of what was parsed from the resume.
    Used by /match, /rank and /insights/gaps (also powers the 'what if I learn X' simulator)."""
    skills_override: Optional[List[str]] = Field(
        None, max_length=200, description="Replaces the skills extracted from the resume when set")
    experience_years: Optional[float] = Field(None, ge=0, le=60)


# ---------------------------------------------------------------- job explorer
class JobSummary(BaseModel):
    job_id: str
    title: str
    role: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    experience: Optional[str] = Field(None, description="As written in the posting, e.g. '5 to 15 Years'")
    skills: List[str] = Field(default_factory=list)
    posting_count: int = 1


class FacetCount(BaseModel):
    value: str
    count: int


class JobSearchResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[JobSummary]
    facets: Dict[str, List[FacetCount]] = Field(
        default_factory=dict, description="Keys: location, company, role. Top 20 values each, for the filter panel")


class SkillSpan(BaseModel):
    skill: str = Field(..., description="Canonical skill name")
    start: int = Field(..., ge=0, description="Character offset in description")
    end: int = Field(..., ge=0)


class JobDetail(JobSummary):
    description: str
    skill_spans: List[SkillSpan] = Field(default_factory=list)


# -------------------------------------------------------------------- insights
class GapRequest(ProfileOverrides):
    resume_text: str = Field(..., min_length=1, max_length=_MAX_TEXT)
    top_n: int = Field(25, ge=5, le=50, description="How many top-ranked jobs to analyse")
    model: Optional[Literal["tfidf", "faiss", "lgbm"]] = None


class SkillGap(BaseModel):
    skill: str
    job_count: int = Field(..., description="Top-N jobs that require this skill and the resume lacks")
    share: float = Field(..., ge=0, le=1, description="job_count / analysed jobs")
    unlocks: int = Field(..., ge=0, description="Jobs whose fit band would improve if this skill were added")
    example_job_ids: List[str] = Field(default_factory=list, max_length=5)


class GapResponse(BaseModel):
    analyzed_jobs: int
    current_skills: List[str]
    gaps: List[SkillGap] = Field(..., description="Sorted by unlocks, then job_count")


# --------------------------------------------------------------- resume review
class ReviewRequest(BaseModel):
    resume_text: str = Field(..., min_length=1, max_length=_MAX_TEXT)


class ReviewCheck(BaseModel):
    id: str = Field(..., description="Stable id, e.g. 'has_contact', 'quantified_achievements', 'length'")
    status: CheckStatus
    title: str
    detail: str


class ReviewResponse(BaseModel):
    score: int = Field(..., ge=0, le=100)
    checks: List[ReviewCheck]


# ----------------------------------------------------------------------- admin
class EngineFeedback(BaseModel):
    total: int
    up_rate: Optional[float] = Field(None, ge=0, le=1)


class AdminStats(BaseModel):
    feedback_total: int
    thumbs_up_rate: Optional[float] = Field(None, ge=0, le=1)
    feedback_by_engine: Dict[str, EngineFeedback] = Field(default_factory=dict)
    feedback_last_7d: List[FacetCount] = Field(default_factory=list, description="value = ISO date, count = rows")
    rank_cache_hits: int = 0
    rank_cache_misses: int = 0
    requests_total: int = 0
    uptime_s: float = 0
    engines: List[str] = Field(default_factory=list)
    total_jobs_indexed: int = 0
    benchmarks: Optional[dict] = Field(None, description="Contents of docs/benchmark_results.json when present")
