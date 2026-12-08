"""
API request/response models (Pydantic v2).
"""

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from backend.src.api.v2_models import ProfileOverrides
from backend.src.config import get_settings
from backend.src.schema import RankedJobItem

EngineName = Literal["tfidf", "faiss", "lgbm"]
_MAX_TEXT = get_settings().max_text_chars


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "loading"]
    engines: List[str]
    unavailable_engines: Dict[str, str] = Field(default_factory=dict)
    default_engine: Optional[str] = None
    total_jobs_indexed: int
    version: str
    backends: Dict[str, str] = Field(default_factory=dict,
                                     description="Which implementation serves feedback, rate limits and cache.")


class EnginesResponse(BaseModel):
    default: str
    available: List[str]
    unavailable: Dict[str, str]


class MatchRequest(ProfileOverrides):
    resume_text: str = Field(..., min_length=1, max_length=_MAX_TEXT)
    job_description: str = Field(..., min_length=1, max_length=_MAX_TEXT)
    job_title: Optional[str] = Field("Target Job", max_length=200)
    model: Optional[EngineName] = Field(None, description="Engine: tfidf, faiss or lgbm. Omit for the default.")


class RankFilters(BaseModel):
    location: Optional[str] = Field(None, max_length=100)
    company: Optional[str] = Field(None, max_length=100)
    title: Optional[str] = Field(None, max_length=100)
    role: Optional[str] = Field(None, max_length=100)
    min_fit_band: Optional[Literal["strong", "good", "partial", "weak"]] = Field(
        None, description="v2: drop jobs below this band")


class RankRequest(ProfileOverrides):
    resume_text: str = Field(..., min_length=1, max_length=_MAX_TEXT)
    top_k: int = Field(10, ge=1, le=50)
    model: Optional[EngineName] = None
    filters: Optional[RankFilters] = None


class RankResponse(BaseModel):
    engine: str
    total_indexed: int
    returned_count: int
    jobs: List[RankedJobItem]


class FeedbackRequest(BaseModel):
    job_id: str = Field(..., max_length=100)
    resume_id: Optional[str] = Field("anonymous", max_length=100)
    engine: Optional[EngineName] = None
    thumbs_up: bool
    notes: Optional[str] = Field(None, max_length=1000)


class FeedbackResponse(BaseModel):
    status: str = "recorded"
    id: Optional[int] = None
