"""
Request-level scoring shared by /match, /rank and /insights/gaps: applies the
user's profile overrides, runs the engine, explains each job and attaches the
calibrated fit (backend/src/matching/fit.py).

The engine always ranks the resume text as given; ``skills_override`` and
``experience_years`` only change skill gaps, components and bands, never the
ranking order.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.src.matching import fit as F
from backend.src.matching.explainer import explain_match
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.parser.resume_parser import estimate_experience_years
from backend.src.schema import FitInfo, MatchResult, RankedJobItem

log = logging.getLogger(__name__)

DEFAULT_JOB_TITLE = "Target Job"


@dataclass
class Profile:
    resume_text: str
    skills: List[str]
    years: Optional[float]


def build_profile(resume_text: str, skills_override: Optional[Sequence[str]] = None,
                  experience_years: Optional[float] = None) -> Profile:
    skills = (F.normalize_skills(skills_override) if skills_override is not None
              else extract_skills_from_text(resume_text))
    years = experience_years if experience_years is not None else estimate_experience_years(resume_text)
    return Profile(resume_text=resume_text, skills=skills, years=years)


def _vectorizer(registry) -> Any:
    tfidf = registry.engines.get("tfidf") if registry is not None else None
    return getattr(tfidf, "vectorizer", None)


def _calibration(engine) -> Optional[F.ScoreCalibration]:
    try:
        return F.calibration_for(engine)
    except Exception as e:  # noqa: BLE001 - fit info is optional; never fail the request over it
        log.warning("No score calibration for %s: %s", engine.name, e)
        return None


@dataclass
class ScoredJob:
    item: RankedJobItem
    inputs: Optional[F.FitInputs]
    job_skills: List[str]


def score_ranked(registry, engine, profile: Profile, ranked: List[Dict[str, Any]]) -> List[ScoredJob]:
    cal = _calibration(engine)
    titles = [r["title"] for r in ranked]
    title_sims = F.title_similarity(_vectorizer(registry), profile.resume_text, titles) if ranked else []
    out = []
    for r, tsim in zip(ranked, title_sims):
        job_skills = list(r.get("skills") or [])
        exp = explain_match(r["score"], profile.skills, job_skills, r["title"], r["company"])
        fit: Optional[FitInfo] = None
        inputs = None
        if cal is not None:
            fit, inputs = F.build_fit(cal, r["score"], profile.skills, job_skills, r.get("experience"),
                                      profile.years, tsim)
        item = RankedJobItem(
            rank=r["rank"], job_id=r["job_id"], title=r["title"], company=r["company"],
            location=r["location"], score=r["score"], matched_skills=exp.matched_skills,
            missing_skills=exp.missing_skills, explanation=exp.explanation,
            posting_count=r.get("posting_count", 1), role=r.get("role") or None,
            experience=r.get("experience") or None, fit=fit,
        )
        out.append(ScoredJob(item=item, inputs=inputs, job_skills=job_skills))
    return out


def rank_with_fit(registry, engine, profile: Profile, top_k: int, filters: Optional[Dict[str, Any]] = None,
                  min_fit_band: Optional[str] = None) -> List[ScoredJob]:
    """Top-k jobs with fit. With ``min_fit_band``, jobs below it are dropped and more
    candidates are fetched (in growing batches) so up to ``top_k`` can still be returned."""
    if not min_fit_band:
        return score_ranked(registry, engine, profile, engine.rank_jobs(profile.resume_text, top_k=top_k,
                                                                        filters=filters))
    total = max(int(getattr(engine, "total_indexed", 0) or 0), top_k)
    k = min(total, max(top_k * 5, 100))
    while True:
        ranked = engine.rank_jobs(profile.resume_text, top_k=k, filters=filters)
        scored = score_ranked(registry, engine, profile, ranked)
        kept = [s for s in scored if s.item.fit is None or F.band_at_least(s.item.fit.fit_band, min_fit_band)]
        if len(kept) >= top_k or len(ranked) < k or k >= total:
            break
        k = min(total, k * 4)
    kept = kept[:top_k]
    for i, s in enumerate(kept, start=1):
        s.item.rank = i
    return kept


def match_with_fit(registry, engine, profile: Profile, job_description: str,
                   job_title: Optional[str]) -> MatchResult:
    score = engine.score_pair(profile.resume_text, job_description)
    job_skills = extract_skills_from_text(job_description)
    result = explain_match(score=score, resume_skills=profile.skills, job_skills=job_skills, job_title=job_title)
    cal = _calibration(engine)
    if cal is not None:
        title = (job_title or "").strip()
        tsim = (F.title_similarity(_vectorizer(registry), profile.resume_text, [title])[0]
                if title and title != DEFAULT_JOB_TITLE else None)
        result.fit, _ = F.build_fit(cal, score, profile.skills, job_skills, job_description, profile.years, tsim)
    return result


# ----------------------------------------------------------------- skill gaps
MAX_GAPS = 15
MAX_EXAMPLES = 5


def skill_gaps(scored: List[ScoredJob]) -> List[Dict[str, Any]]:
    """Missing skills across the jobs: how many jobs need each one, and how many
    would move up a fit band if just that skill were added (bands are recomputed
    from the stored components; the engine is not re-run)."""
    stats: Dict[str, Dict[str, Any]] = {}
    for s in scored:
        current = s.inputs.band() if s.inputs is not None else None
        improves = s.inputs is not None and F.BAND_RANK[s.inputs.band(extra_matched=1)] > F.BAND_RANK[current]
        for skill in s.item.missing_skills:
            st = stats.setdefault(skill, {"skill": skill, "job_count": 0, "unlocks": 0, "example_job_ids": []})
            st["job_count"] += 1
            st["unlocks"] += int(improves)
            if len(st["example_job_ids"]) < MAX_EXAMPLES:
                st["example_job_ids"].append(s.item.job_id)
    n = max(len(scored), 1)
    gaps = sorted(stats.values(), key=lambda g: (-g["unlocks"], -g["job_count"], g["skill"].lower()))[:MAX_GAPS]
    for g in gaps:
        g["share"] = round(g["job_count"] / n, 3)
    return gaps


def split_filters(filters: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Engine filters (substring fields) and the presentation-only ``min_fit_band``."""
    if not filters:
        return None, None
    f = dict(filters)
    band = f.pop("min_fit_band", None)
    return (f or None), band
