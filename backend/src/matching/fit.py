"""
Fit bands: a calibrated, engine-independent reading of a match.

Raw scores are not comparable across engines (the same top job scores ~24 on
tfidf, ~45 on faiss and ~68 on lgbm), so every score is first turned into a
**percentile** of that engine's own score distribution. The distribution is the
scores each engine gives to the top-``CALIBRATION_TOP_K`` jobs it returns for a
fixed sample of resumes (``data/processed/resumes_clean.parquet``), i.e. the
jobs a user actually sees. It is stored per engine in
``models/score_calibration.json`` (built by ``build_artifacts``, or lazily the
first time an engine is used).

The band is then a blend of three signals, each in 0..1::

    fit_score = 0.40 * percentile / 100
              + 0.30 * skill_coverage      (share of the job's skills the candidate has)
              + 0.30 * experience_fit      (1 = meets the minimum years; years/min below it)

A signal that cannot be computed (job lists no skills, years unknown) is left
out and the remaining weights are rescaled to sum to 1. Bands::

    strong  fit_score >= 0.65
    good    fit_score >= 0.55
    partial fit_score >= 0.45
    weak    otherwise

Weights and thresholds come from a small grid on the HF *train* split
(``validate_fit_bands --tune``): settings whose mean human label is strictly
ordered strong > good > partial > weak on every engine. Of the shortlisted
train-valid settings this one has the most balanced bands (each >15% of train
pairs) and is the one that also stays ordered on the held-out test split for all
three engines (the train-best setting tied good/partial on faiss there). The
signal is modest: the engine percentile's Spearman correlation with the human
label is 0.11-0.16 on the test split, coverage 0.14, experience 0.08.

Skills and experience are part of the blend on purpose: the "what if I learn X"
simulator (``skills_override``) and experience edits move bands without
re-running the engine. Bands never change the ranking order; they are a
presentation layer and a filter (``min_fit_band``).

Validated against human labels by ``backend/scripts/validate_fit_bands.py``.
"""

import hashlib
import json
import logging
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from backend.src.config import get_settings
from backend.src.schema import ExperienceFit, FitBand, FitInfo, ScoreComponents

log = logging.getLogger(__name__)

BANDS: Tuple[FitBand, ...] = ("weak", "partial", "good", "strong")
BAND_RANK: Dict[str, int] = {b: i for i, b in enumerate(BANDS)}

WEIGHT_PERCENTILE = 0.40
WEIGHT_SKILLS = 0.30
WEIGHT_EXPERIENCE = 0.30
BAND_THRESHOLDS: Tuple[Tuple[FitBand, float], ...] = (("strong", 0.65), ("good", 0.55), ("partial", 0.45))

CALIBRATION_VERSION = 1
CALIBRATION_TOP_K = 50
CALIBRATION_RESUMES = 200
TITLE_HEAD_CHARS = 300


# ------------------------------------------------------------------ experience
_RANGE_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*(?:to|-|–)\s*(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)", re.I)
_MIN_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)", re.I)


def parse_experience_range(text: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    """'5 to 15 Years' -> (5, 15); '3+ years' -> (3, None); unparseable -> (None, None)."""
    if not text or not isinstance(text, str):
        return None, None
    m = _RANGE_RE.search(text)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return (lo, hi) if lo <= hi else (hi, lo)
    m = _MIN_RE.search(text)
    if m:
        return float(m.group(1)), None
    return None, None


def experience_fit(job_experience: Optional[str],
                   candidate_years: Optional[float]) -> Tuple[ExperienceFit, Optional[float]]:
    """Experience details plus the 0..1 component (None if either side is unknown)."""
    lo, hi = parse_experience_range(job_experience)
    info = ExperienceFit(required_min=lo, required_max=hi, candidate_years=candidate_years)
    if lo is None or candidate_years is None:
        return info, None
    if candidate_years < lo:
        info.status = "below"
        value = candidate_years / lo if lo > 0 else 1.0
    elif hi is not None and candidate_years > hi:
        info.status = "above"
        value = 1.0
    else:
        info.status = "meets"
        value = 1.0
    return info, round(float(value), 3)


# ------------------------------------------------------------------- the blend
def blend(percentile: float, skill_coverage: Optional[float], experience: Optional[float]) -> float:
    """Weighted 0..1 fit score; missing signals are dropped and weights renormalised."""
    parts = [(WEIGHT_PERCENTILE, percentile / 100.0)]
    if skill_coverage is not None:
        parts.append((WEIGHT_SKILLS, skill_coverage))
    if experience is not None:
        parts.append((WEIGHT_EXPERIENCE, experience))
    total = sum(w for w, _ in parts)
    return sum(w * v for w, v in parts) / total


def band_for(fit_score: float) -> FitBand:
    for band, threshold in BAND_THRESHOLDS:
        if fit_score >= threshold - 1e-9:
            return band
    return "weak"


def band_at_least(band: str, minimum: str) -> bool:
    return BAND_RANK[band] >= BAND_RANK[minimum]


# ------------------------------------------------------------- skill handling
def normalize_skills(skills: Iterable[str]) -> List[str]:
    """Map user-entered skills onto canonical taxonomy names where possible
    ('kubernetes' -> 'Kubernetes'); unknown skills are kept as typed."""
    from backend.src.nlp.skill_extractor import get_skill_extractor

    ext = get_skill_extractor()
    lookup = _canonical_lookup()
    out = set()
    for s in skills:
        s = (s or "").strip()
        if s:
            out.add(ext.taxonomy.get(s.lower()) or lookup.get(s.lower()) or s)
    return sorted(out)


@lru_cache(maxsize=1)
def _canonical_lookup() -> Dict[str, str]:
    from backend.src.nlp.skill_extractor import get_skill_extractor

    ext = get_skill_extractor()
    return {n.lower(): n for n in set(ext.canonical_skills) | set(ext.taxonomy.values())}


def skill_coverage(resume_skills: Iterable[str], job_skills: Sequence[str]) -> Optional[float]:
    job = set(job_skills)
    if not job:
        return None
    return len(set(resume_skills) & job) / len(job)


# ------------------------------------------------------------ title similarity
def title_similarity(vectorizer, resume_text: str, titles: Sequence[Optional[str]]) -> List[Optional[float]]:
    """TF-IDF-weighted share of each job title's terms that appear in the resume's
    first ``TITLE_HEAD_CHARS`` characters (its headline). 1.0 = the whole title
    appears; None when the title has no known terms."""
    if vectorizer is None or not titles:
        return [None] * len(titles)
    head = (resume_text or "")[:TITLE_HEAD_CHARS]
    present = (vectorizer.transform([head]) > 0).astype(np.float64)
    t = vectorizer.transform([t or "" for t in titles])
    t2 = t.multiply(t)
    num = np.asarray((t2 @ present.T).todense()).ravel()
    den = np.asarray(t2.sum(axis=1)).ravel()
    return [round(float(min(1.0, n / d)), 3) if d > 0 else None for n, d in zip(num, den)]


# ----------------------------------------------------------------- calibration
@dataclass
class ScoreCalibration:
    engine: str
    quantiles: np.ndarray  # 101 values: the 0th..100th percentile of returned scores
    source: str = "resumes"

    def percentile(self, score: float) -> float:
        q = self.quantiles
        if score <= q[0]:
            return 0.0
        if score >= q[-1]:
            return 100.0
        # average of the left/right interpolation handles plateaus (many equal scores)
        grid = np.linspace(0, 100, len(q))
        left = np.interp(score, q, grid)
        right = 100.0 - np.interp(-score, -q[::-1], grid)
        return round(float(np.clip((left + right) / 2, 0, 100)), 1)

    def text_similarity(self, score: float) -> float:
        """Engine score relative to its calibrated 99th percentile, clipped to 0..1."""
        ref = float(self.quantiles[99]) or 1.0
        return round(float(np.clip(score / ref, 0.0, 1.0)), 3)

    def to_dict(self) -> dict:
        return {"engine": self.engine, "source": self.source,
                "quantiles": [round(float(v), 4) for v in self.quantiles]}


_LOCK = threading.Lock()


def engine_fingerprint(engine) -> str:
    """Changes whenever the corpus (or, for lgbm, the score calibration) changes."""
    meta = getattr(engine, "meta", None)
    ids = "|".join(map(str, meta["job_id"])) if meta is not None and len(meta) else ""
    extra = ""
    cal = getattr(engine, "calibrator", None)
    if cal is not None:
        extra = f"|{getattr(cal, 'a', '')}|{getattr(cal, 'b', '')}|{getattr(engine, 'model_features', '')}"
    digest = hashlib.sha1(f"{engine.name}|{ids}{extra}".encode("utf-8")).hexdigest()[:16]
    return f"{engine.name}:{len(meta) if meta is not None else 0}:{digest}"


def calibration_queries(n: int = CALIBRATION_RESUMES, engine=None) -> Tuple[List[str], str]:
    """Resume texts used to sample the score distribution, and their source.

    Falls back to pseudo-resumes made from the indexed jobs (title, role, skills)
    when the resume corpus is not available."""
    import pandas as pd

    path = get_settings().processed_dir / "resumes_clean.parquet"
    if path.exists():
        df = pd.read_parquet(path, columns=["raw_text", "split"])
        df = df[df["split"] != "test"]
        texts = df.sample(n=min(n, len(df)), random_state=0)["raw_text"].astype(str).tolist()
        if texts:
            return texts, "resumes"
    meta = getattr(engine, "meta", None)
    if meta is None or not len(meta):
        return [], "none"
    rows = meta.sample(n=min(n, len(meta)), random_state=0)
    texts = [f"{r['title']}. {r['role']}. Skills: {', '.join(list(r['skills']))}."
             for r in rows.to_dict(orient="records")]
    log.warning("Resume corpus not found at %s; calibrating %s on job-derived queries", path, engine.name)
    return texts, "jobs"


def compute_calibration(engine, queries: Sequence[str], source: str = "resumes",
                        top_k: int = CALIBRATION_TOP_K) -> ScoreCalibration:
    scores: List[float] = []
    for text in queries:
        scores.extend(float(r["score"]) for r in engine.rank_jobs(text, top_k=top_k))
    if not scores:
        scores = [0.0, 100.0]
    q = np.percentile(np.asarray(scores, dtype=np.float64), np.arange(101))
    return ScoreCalibration(engine=engine.name, quantiles=np.maximum.accumulate(q), source=source)


def _read_file(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("version") == CALIBRATION_VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"version": CALIBRATION_VERSION, "engines": {}}


def save_calibration(cal: ScoreCalibration, fingerprint: str, path: Optional[Path] = None) -> Path:
    path = Path(path or get_settings().score_calibration_path)
    data = _read_file(path)
    data["description"] = ("Per-engine score distribution (101 quantiles) of the top-"
                           f"{CALIBRATION_TOP_K} jobs returned for {CALIBRATION_RESUMES} sample resumes. "
                           "See backend/src/matching/fit.py.")
    data["engines"][fingerprint] = cal.to_dict()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def calibration_for(engine, *, persist: bool = False, force: bool = False) -> ScoreCalibration:
    """The engine's calibration: cached on the engine, else read from
    ``models/score_calibration.json``, else computed (and saved when ``persist``)."""
    cached = getattr(engine, "_score_calibration", None)
    if cached is not None and not force:
        return cached
    with _LOCK:
        cached = getattr(engine, "_score_calibration", None)
        if cached is not None and not force:
            return cached
        fp = engine_fingerprint(engine)
        path = get_settings().score_calibration_path
        entry = None if force else _read_file(path)["engines"].get(fp)
        if entry is not None:
            cal = ScoreCalibration(engine=engine.name, quantiles=np.asarray(entry["quantiles"], dtype=np.float64),
                                   source=entry.get("source", "resumes"))
        else:
            queries, source = calibration_queries(engine=engine)
            cal = compute_calibration(engine, queries, source)
            if persist and source == "resumes":
                try:
                    save_calibration(cal, fp, path)
                    log.info("Saved %s score calibration to %s", engine.name, path)
                except OSError as e:
                    log.warning("Could not save score calibration: %s", e)
        engine._score_calibration = cal
        return cal


# ------------------------------------------------------------------ assembling
@dataclass
class FitInputs:
    """Everything the band depends on, kept so bands can be recomputed cheaply
    (e.g. /insights/gaps adds one skill at a time)."""
    percentile: float
    matched: int
    job_skill_count: int
    experience: Optional[float]

    def coverage(self, extra_matched: int = 0) -> Optional[float]:
        if self.job_skill_count == 0:
            return None
        return min(1.0, (self.matched + extra_matched) / self.job_skill_count)

    def band(self, extra_matched: int = 0) -> FitBand:
        return band_for(blend(self.percentile, self.coverage(extra_matched), self.experience))


def build_fit(calibration: ScoreCalibration, score: float, resume_skills: Iterable[str],
              job_skills: Sequence[str], job_experience: Optional[str], candidate_years: Optional[float],
              title_sim: Optional[float]) -> Tuple[FitInfo, FitInputs]:
    job = set(job_skills)
    matched = len(set(resume_skills) & job)
    exp_info, exp_value = experience_fit(job_experience, candidate_years)
    inputs = FitInputs(percentile=calibration.percentile(score), matched=matched,
                       job_skill_count=len(job), experience=exp_value)
    coverage = inputs.coverage()
    info = FitInfo(
        fit_band=inputs.band(),
        percentile=inputs.percentile,
        components=ScoreComponents(
            skill_coverage=round(coverage, 3) if coverage is not None else 0.0,
            text_similarity=calibration.text_similarity(score),
            experience_fit=exp_value,
            title_similarity=title_sim,
        ),
        experience=exp_info,
    )
    return info, inputs
