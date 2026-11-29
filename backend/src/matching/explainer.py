"""
Skill-gap analysis and plain-language explanations, grounded only in skills
actually found in the resume and the job text.
"""

from typing import List, Optional

from backend.src.schema import MatchResult


def _fit_label(coverage: float) -> str:
    if coverage >= 0.75:
        return "Strong skill fit"
    if coverage >= 0.4:
        return "Partial skill fit"
    return "Weak skill fit"


def explain_match(
    score: float,
    resume_skills: List[str],
    job_skills: List[str],
    job_title: Optional[str] = "Target Role",
    company: Optional[str] = "",
) -> MatchResult:
    res = set(resume_skills)
    job = set(job_skills)
    matched = sorted(res & job)
    missing = sorted(job - res)

    if not job:
        explanation = (
            f"No specific skills were detected in the {job_title} posting, so this score "
            "reflects overall text similarity only."
        )
    elif not matched:
        explanation = f"No required skills found in the resume. Missing: {', '.join(missing[:4])}."
    elif not missing:
        explanation = f"All {len(job)} detected skills are covered, including {', '.join(matched[:4])}."
    else:
        coverage = len(matched) / len(job)
        explanation = (
            f"{_fit_label(coverage)} ({coverage:.0%} of {len(job)} skills). Shows {', '.join(matched[:4])}. "
            f"To close the gap, build or highlight: {', '.join(missing[:3])}."
        )

    return MatchResult(
        score=round(float(score), 1),
        matched_skills=matched,
        missing_skills=missing,
        explanation=explanation,
        title=job_title,
        company=company,
    )
