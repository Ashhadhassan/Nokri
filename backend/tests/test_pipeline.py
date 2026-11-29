"""Unit tests for extraction, parsing, explanations, features and the lexical ranker."""

import math

import numpy as np
import pytest

from backend.src.matching.explainer import explain_match
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.parser.resume_parser import (
    UnsupportedDocumentError,
    clean_extracted_text,
    estimate_experience_years,
    parse_resume_bytes,
    parse_resume_file,
    parse_resume_text,
)
from backend.src.ranking.base import top_k_indices
from backend.src.ranking.corpus import apply_filters, prepare_corpus
from backend.src.ranking.features import FEATURE_NAMES, build_features, required_years
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker
from backend.tests.conftest import RESUME


# ------------------------------------------------------------ skill extraction
def test_skill_extractor_basic():
    skills = extract_skills_from_text("Full Stack Engineer with Python, JavaScript, Docker, and AWS.")
    assert {"Python", "JavaScript", "Docker", "Amazon Web Services"} <= set(skills)


@pytest.mark.parametrize("text,absent", [
    ("We go to market quickly and go the extra mile.", "Go"),
    ("Executive Chef running a busy kitchen.", "Chef"),
    ("Please find my CV attached.", "Computer Vision"),
    ("Measured 5 ml samples in the lab.", "Machine Learning"),
    ("Spring semester internship.", "Spring Boot"),
])
def test_ambiguous_aliases_do_not_fire(text, absent):
    assert absent not in extract_skills_from_text(text)


@pytest.mark.parametrize("text,present", [
    ("Backend services written in Go and Python.", "Go"),
    ("Infrastructure managed with Chef and Terraform.", "Chef"),
    ("Built ML pipelines for fraud detection.", "Machine Learning"),
])
def test_ambiguous_aliases_fire_in_technical_context(text, present):
    assert present in extract_skills_from_text(text)


# ----------------------------------------------------------------- parsing
def test_parse_text_keeps_unicode_and_years():
    parsed = parse_resume_text("José Müller — data scientist, 7+ years of experience with SQL and pandas.")
    assert "José Müller" in parsed.raw_text
    assert "SQL" in parsed.skills
    assert parsed.experience_years == 7


def test_clean_text_collapses_whitespace():
    assert clean_extracted_text("a\n\n  b\tc") == "a b c"


def test_parse_docx_bytes(docx_bytes):
    parsed = parse_resume_bytes(docx_bytes, filename="cv.docx")
    assert "Python" in parsed.skills and "Docker" in parsed.skills
    assert parsed.experience_years == 6


def test_parse_sample_pdf():
    from pathlib import Path

    pdfs = sorted(Path("data/sample_resumes").glob("*.pdf"))
    assert pdfs, "sample resumes missing"
    parsed = parse_resume_file(pdfs[0])
    assert len(parsed.raw_text) > 50 and parsed.skills


def test_legacy_doc_rejected():
    with pytest.raises(UnsupportedDocumentError):
        parse_resume_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 100, filename="old.doc")


def test_unknown_binary_rejected():
    with pytest.raises(UnsupportedDocumentError):
        parse_resume_bytes(b"\x89PNG....", filename="photo.png")


def test_experience_years_ignores_absurd_values():
    assert estimate_experience_years("over 100 years of experience") is None


# ----------------------------------------------------------------- explainer
def test_explainer():
    r = explain_match(85.0, ["Python", "Docker"], ["Python", "Docker", "Kubernetes", "AWS"], "DevOps Engineer")
    assert r.score == 85.0
    assert r.matched_skills == ["Docker", "Python"]
    assert r.missing_skills == ["AWS", "Kubernetes"]
    assert "50%" in r.explanation


def test_explainer_no_job_skills():
    assert "text similarity" in explain_match(40, ["Python"], [], "Analyst").explanation


# ----------------------------------------------------------------- features
def test_features_shape_and_values():
    X = build_features([0.8], [0.6], ["Python", "Docker"], [["Python", "Docker", "Kubernetes"]], 6.0, [5.0])
    assert X.shape == (1, len(FEATURE_NAMES))
    row = dict(zip(FEATURE_NAMES, X[0]))
    assert row["skill_coverage"] == pytest.approx(2 / 3)
    assert row["missing_skill_count"] == 1
    assert row["experience_gap_years"] == 1


def test_features_missing_values_are_nan():
    X = build_features([0.5], [0.5], ["Python"], [[]], None, [None])
    row = dict(zip(FEATURE_NAMES, X[0]))
    assert math.isnan(row["skill_coverage"]) and math.isnan(row["experience_gap_years"])


@pytest.mark.parametrize("text,years", [("5 to 15 Years", 5), ("3+ years in sales", 3), ("no requirement", None)])
def test_required_years(text, years):
    assert required_years(text) == years


# -------------------------------------------------------------------- corpus
def test_prepare_corpus_dedupes_and_counts(small_corpus):
    assert small_corpus["posting_count"].sum() == 4000
    assert small_corpus["job_id"].is_unique
    assert len(small_corpus) < 4000


def test_job_skills_are_canonical(small_corpus):
    from backend.src.nlp.skill_extractor import get_skill_extractor

    ex = get_skill_extractor()
    vocab = set(ex.taxonomy.values()) | ex.canonical_skills
    skills = [s for lst in small_corpus["skills"] for s in lst]
    assert skills and all(s in vocab for s in skills)
    assert not any("(e.g." in s for s in skills)


def test_apply_filters(small_corpus):
    loc = small_corpus["location"].iloc[0].split(",")[0]
    mask = apply_filters(small_corpus, {"location": loc})
    assert mask.any() and small_corpus[mask]["location"].str.contains(loc, case=False).all()


def test_top_k_indices_respects_mask():
    scores = np.array([0.9, 0.8, 0.7, 0.6])
    assert list(top_k_indices(scores, 2, np.array([False, True, True, True]))) == [1, 2]
    assert list(top_k_indices(scores, 10)) == [0, 1, 2, 3]


# --------------------------------------------------------------------- TF-IDF
def test_tfidf_scores_and_ranks(tfidf):
    s = tfidf.score_pair("Python developer", "Looking for a Python software engineer")
    assert 0 < s <= 100
    ranked = tfidf.rank_jobs(RESUME, top_k=5)
    assert len(ranked) == 5
    assert [r["rank"] for r in ranked] == [1, 2, 3, 4, 5]
    assert all(a["score"] >= b["score"] for a, b in zip(ranked, ranked[1:]))
    assert len({r["job_id"] for r in ranked}) == 5


def test_tfidf_filtered_rank_returns_k(tfidf, small_corpus):
    loc = small_corpus["location"].value_counts().index[0].split(",")[0]
    ranked = tfidf.rank_jobs(RESUME, top_k=3, filters={"location": loc})
    assert len(ranked) == 3 and all(loc.lower() in r["location"].lower() for r in ranked)


def test_tfidf_save_load_roundtrip(tfidf, tmp_path):
    path = tfidf.save(tmp_path / "t.pkl")
    loaded = TFIDFJobRanker.load(path)
    assert loaded.rank_jobs(RESUME, 3) == tfidf.rank_jobs(RESUME, 3)


def test_prepare_corpus_handles_missing_columns():
    import pandas as pd

    df = pd.DataFrame({"job_id": [1, 2], "title": ["A", "A"], "description": ["same", "same"], "skills": [[], []]})
    out = prepare_corpus(df)
    assert len(out) == 1 and out["posting_count"].iloc[0] == 2
