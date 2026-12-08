"""Fit-band building blocks, score calibration and feedback statistics."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from backend.src.config import get_settings
from backend.src.matching import fit as F
from backend.tests.conftest import RESUME


@pytest.mark.parametrize("text, expected", [
    ("5 to 15 Years", (5.0, 15.0)),
    ("2-4 yrs", (2.0, 4.0)),
    ("0 to 12 Years", (0.0, 12.0)),
    ("At least 3+ years in sales", (3.0, None)),
    ("Not specified", (None, None)),
    ("", (None, None)),
    (None, (None, None)),
])
def test_parse_experience_range(text, expected):
    assert F.parse_experience_range(text) == expected


def test_experience_fit_statuses():
    info, v = F.experience_fit("5 to 15 Years", 3)
    assert info.status == "below" and v == pytest.approx(0.6)
    assert F.experience_fit("5 to 15 Years", 5)[0].status == "meets"
    info, v = F.experience_fit("5 to 15 Years", 20)
    assert info.status == "above" and v == 1.0
    info, v = F.experience_fit("5 to 15 Years", None)
    assert info.status == "unknown" and v is None and info.required_min == 5
    assert F.experience_fit("0 to 12 Years", 0)[1] == 1.0
    assert F.experience_fit("Not specified", 4)[1] is None


def test_blend_renormalises_missing_parts():
    assert F.blend(100, 1.0, 1.0) == pytest.approx(1.0)
    assert F.blend(0, 0.0, 0.0) == 0.0
    assert F.blend(80, None, None) == pytest.approx(0.8)
    w = F.WEIGHT_PERCENTILE + F.WEIGHT_SKILLS
    assert F.blend(50, 1.0, None) == pytest.approx((F.WEIGHT_PERCENTILE * 0.5 + F.WEIGHT_SKILLS) / w)


def test_bands_are_ordered_thresholds():
    thresholds = [t for _, t in F.BAND_THRESHOLDS]
    assert thresholds == sorted(thresholds, reverse=True)
    assert F.band_for(1.0) == "strong" and F.band_for(0.0) == "weak"
    for band, t in F.BAND_THRESHOLDS:
        assert F.band_for(t) == band
    assert F.band_at_least("strong", "good") and not F.band_at_least("partial", "good")


def test_adding_skills_never_lowers_the_band():
    for matched in range(0, 10):
        inputs = F.FitInputs(percentile=60, matched=matched, job_skill_count=10, experience=0.5)
        assert F.BAND_RANK[inputs.band(extra_matched=1)] >= F.BAND_RANK[inputs.band()]


def test_percentile_is_monotone_and_handles_plateaus():
    cal = F.ScoreCalibration("x", np.maximum.accumulate(np.percentile([1, 2, 2, 2, 2, 3, 10], np.arange(101))))
    values = [cal.percentile(s) for s in np.linspace(0, 12, 50)]
    assert values == sorted(values) and values[0] == 0 and values[-1] == 100
    assert 0 < cal.percentile(2) < 100
    assert 0 <= cal.text_similarity(5) <= 1


def test_title_similarity(tfidf):
    sims = F.title_similarity(tfidf.vectorizer, RESUME, ["Software Engineer", "Sales Manager", "", "zzqx"])
    assert sims[0] == 1.0 and sims[1] == 0.0 and sims[2] is None and sims[3] is None


def test_normalize_skills_maps_to_canonical():
    assert F.normalize_skills(["python", " Docker ", "", "aws", "Underwater Basket Weaving"]) == sorted(
        {"Python", "Docker", "Amazon Web Services", "Underwater Basket Weaving"})


def test_calibration_persists_and_reloads(tfidf, tmp_path, monkeypatch):
    monkeypatch.setenv("MATCHER_MODELS_DIR", str(tmp_path))
    get_settings.cache_clear()

    class Engine:  # a fresh object, so the calibration cached on the session tfidf is not reused
        name = "tfidf"
        meta = tfidf.meta
        rank_jobs = staticmethod(tfidf.rank_jobs)

    try:
        e1 = Engine()
        cal = F.calibration_for(e1, persist=True)
        assert cal.source == "resumes" and len(cal.quantiles) == 101
        assert np.all(np.diff(cal.quantiles) >= 0)
        assert (tmp_path / "score_calibration.json").exists()
        e2 = Engine()
        monkeypatch.setattr(F, "compute_calibration", lambda *a, **k: pytest.fail("should load from file"))
        assert np.allclose(F.calibration_for(e2).quantiles, cal.quantiles, atol=1e-3)
    finally:
        get_settings.cache_clear()


def test_feedback_stats_window(tmp_path):
    from backend.src.storage.feedback import FeedbackRecord, SQLFeedbackStore

    store = SQLFeedbackStore(f"sqlite:///{(tmp_path / 'fb.db').as_posix()}")
    store.init()
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    for days_ago, up, engine in ((0, True, "tfidf"), (0, False, "tfidf"), (3, True, "lgbm"), (6, True, None),
                                 (10, False, "faiss")):
        store.add(FeedbackRecord(job_id="J", resume_hash="h", thumbs_up=up, engine=engine,
                                 ts=now - timedelta(days=days_ago)))
    s = store.stats(days=7, now=now)
    assert s.total == 5 and s.thumbs_up == 3 and s.up_rate == pytest.approx(0.6)
    assert s.by_engine == {"tfidf": (2, 1), "lgbm": (1, 1), "unknown": (1, 1), "faiss": (1, 0)}
    assert [d for d, _ in s.per_day] == [(now - timedelta(days=i)).date().isoformat() for i in range(6, -1, -1)]
    assert dict(s.per_day) == {"2026-12-02": 1, "2026-12-03": 0, "2026-12-04": 0, "2026-12-05": 1,
                               "2026-12-06": 0, "2026-12-07": 0, "2026-12-08": 2}
    empty = SQLFeedbackStore("sqlite://")
    empty.init()
    assert empty.stats().total == 0 and empty.stats().up_rate is None
    store.close()
    empty.close()
