"""
Pairwise ranking features for the LightGBM re-ranker.

Training (backend/scripts/train_ranker.py) and serving (lgbm_ranker.py) both
call ``build_features`` so the model sees identically computed inputs.
Features that cannot be computed for a pair are NaN; LightGBM handles missing
values natively, which is better than inventing a default.
"""

import re
from typing import List, Optional, Sequence

import numpy as np

FEATURE_NAMES: List[str] = [
    "semantic_sim",
    "tfidf_sim",
    "skill_coverage",
    "matched_skill_count",
    "missing_skill_count",
    "resume_skill_count",
    "job_skill_count",
    "experience_gap_years",
]

_REQ_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|-|–|to\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE
)


def required_years(text: str) -> Optional[float]:
    """Smallest 'N years' requirement stated in a job text (e.g. '5 to 15 Years' -> 5)."""
    if not text:
        return None
    vals = [float(m.group(1)) for m in _REQ_YEARS_RE.finditer(text)]
    vals = [v for v in vals if 0 <= v <= 40]
    return min(vals) if vals else None


def skill_stats(resume_skills: Sequence[str], job_skills: Sequence[str]):
    r = {s.lower() for s in resume_skills}
    j = {s.lower() for s in job_skills}
    matched = len(r & j)
    coverage = matched / len(j) if j else np.nan
    return coverage, matched, len(j) - matched, len(r), len(j)


def build_features(
    semantic_sims: Sequence[float],
    tfidf_sims: Sequence[float],
    resume_skills: Sequence[str],
    job_skills: Sequence[Sequence[str]],
    resume_years: Optional[float],
    job_required_years: Sequence[Optional[float]],
) -> np.ndarray:
    """Feature matrix (n_jobs, len(FEATURE_NAMES)) for one resume against n jobs."""
    rows = []
    for sem, lex, js, req in zip(semantic_sims, tfidf_sims, job_skills, job_required_years):
        coverage, matched, missing, n_r, n_j = skill_stats(resume_skills, js)
        gap = (resume_years - req) if (resume_years is not None and req is not None) else np.nan
        rows.append([sem, lex, coverage, matched, missing, n_r, n_j, gap])
    return np.asarray(rows, dtype=np.float32).reshape(-1, len(FEATURE_NAMES))
