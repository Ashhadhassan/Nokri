"""v2 API: fit info, profile overrides, job explorer, insights, resume review and admin stats.

TF-IDF-only registry built from the committed corpus (fast, no model download).
Unlike test_api.py the data directory is left in place (descriptions for
/jobs/{id} come from data/processed); feedback goes to a temporary SQLite file.
"""

import time
from contextlib import contextmanager

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.src.config import get_settings
from backend.src.engines import EngineRegistry
from backend.tests.conftest import RESUME

BANDS = ["weak", "partial", "good", "strong"]

GOOD_RESUME = """Jane Doe
Senior Software Engineer
jane.doe@example.com | +1 (415) 555-0100 | San Francisco

SUMMARY
Backend engineer with 7 years of experience building Python services.

EXPERIENCE
Senior Software Engineer, Acme Corp (2019 - 2024)
- Built a Python and Django REST API serving 2M requests per day with 99.9% uptime
- Reduced PostgreSQL query latency by 45% by redesigning indexes
- Led a team of 4 engineers migrating 30 services to Docker and Kubernetes
- Cut cloud costs by $120k per year by right-sizing Amazon Web Services instances
Software Engineer, Beta Inc (2016 - 2019)
- Designed CI/CD pipelines with Jenkins and Git, shortening releases from 2 weeks to 2 days
- Wrote 300+ unit tests in pytest, raising coverage from 40% to 85%
- Implemented Redis caching that lowered p95 latency from 800 ms to 120 ms
- Mentored 3 junior developers and ran weekly code reviews

EDUCATION
BSc Computer Science, State University, 2016

SKILLS
Python, Django, Flask, SQL, PostgreSQL, Redis, Docker, Kubernetes, Amazon Web Services, Git, Linux, Jenkins
""" + "\n".join(f"- Delivered project {i} on time across 3 teams and 5 stakeholders with clear documentation "
                 f"and measurable outcomes for the business" for i in range(1, 16))


def _client(tfidf, tmp_path, monkeypatch, **env):
    monkeypatch.setenv("MATCHER_DATABASE_URL", f"sqlite:///{(tmp_path / 'feedback.db').as_posix()}")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    from backend.src.api.main import create_app

    reg = EngineRegistry(engines={"tfidf": tfidf}, errors={"faiss": "not built"}, default="tfidf")
    return TestClient(create_app(reg))


@pytest.fixture
def client(tfidf, tmp_path, monkeypatch):
    with _client(tfidf, tmp_path, monkeypatch) as c:
        yield c
    get_settings.cache_clear()


@contextmanager
def make_client(tfidf, tmp_path, monkeypatch, **env):
    try:
        with _client(tfidf, tmp_path, monkeypatch, **env) as c:
            yield c
    finally:
        get_settings.cache_clear()


def rank(client, **body):
    r = client.post("/rank", json={"resume_text": RESUME, "top_k": 10, **body})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ fit on /rank
def test_rank_items_carry_fit_role_and_experience(client):
    body = rank(client)
    assert body["returned_count"] == 10
    for job in body["jobs"]:
        assert job["role"] and job["experience"]
        fit = job["fit"]
        assert fit["fit_band"] in BANDS and 0 <= fit["percentile"] <= 100
        comp = fit["components"]
        assert 0 <= comp["skill_coverage"] <= 1 and 0 <= comp["text_similarity"] <= 1
        assert comp["experience_fit"] is None or 0 <= comp["experience_fit"] <= 1
        assert comp["title_similarity"] is None or 0 <= comp["title_similarity"] <= 1
        n_job = len(job["matched_skills"]) + len(job["missing_skills"])
        if n_job:
            assert comp["skill_coverage"] == pytest.approx(len(job["matched_skills"]) / n_job, abs=1e-3)
        assert fit["experience"]["candidate_years"] == 6.0  # "6 years of experience" in RESUME
    pct = [j["fit"]["percentile"] for j in body["jobs"]]
    assert pct == sorted(pct, reverse=True)  # percentile is monotone in score


def test_fit_does_not_change_ranking(client, tfidf):
    body = rank(client, top_k=15)
    direct = tfidf.rank_jobs(RESUME, top_k=15)
    assert [j["job_id"] for j in body["jobs"]] == [r["job_id"] for r in direct]
    assert [j["score"] for j in body["jobs"]] == [r["score"] for r in direct]


def test_skills_override_moves_coverage_and_bands_not_order(client):
    base = rank(client)
    target = next(j for j in base["jobs"] if j["missing_skills"])
    extracted = sorted(set(j for job in base["jobs"] for j in job["matched_skills"]))
    learned = extracted + [s.lower() for s in target["missing_skills"]]  # lower-case: canonicalised
    after = rank(client, skills_override=learned)
    assert [j["job_id"] for j in after["jobs"]] == [j["job_id"] for j in base["jobs"]]
    moved = next(j for j in after["jobs"] if j["job_id"] == target["job_id"])
    assert moved["missing_skills"] == [] and moved["fit"]["components"]["skill_coverage"] == 1.0
    assert BANDS.index(moved["fit"]["fit_band"]) >= BANDS.index(target["fit"]["fit_band"])
    for b, a in zip(base["jobs"], after["jobs"]):
        assert a["fit"]["components"]["skill_coverage"] >= b["fit"]["components"]["skill_coverage"]
        assert BANDS.index(a["fit"]["fit_band"]) >= BANDS.index(b["fit"]["fit_band"])

    none = rank(client, skills_override=[])
    assert all(j["matched_skills"] == [] for j in none["jobs"])


def test_experience_override(client):
    low = rank(client, experience_years=0.5)
    for job in low["jobs"]:
        exp = job["fit"]["experience"]
        assert exp["candidate_years"] == 0.5
        if exp["required_min"]:
            assert exp["status"] == "below"
            assert job["fit"]["components"]["experience_fit"] == pytest.approx(0.5 / exp["required_min"], abs=1e-3)
    high = rank(client, experience_years=40)
    assert all(j["fit"]["experience"]["status"] in ("above", "meets") for j in high["jobs"])
    assert all(j["fit"]["components"]["experience_fit"] == 1.0 for j in high["jobs"])


def test_rank_cache_key_includes_overrides(client):
    r1 = client.post("/rank", json={"resume_text": RESUME, "top_k": 5})
    assert r1.headers["x-cache"] == "miss"
    assert client.post("/rank", json={"resume_text": RESUME, "top_k": 5}).headers["x-cache"] == "hit"
    what_if = {"resume_text": RESUME, "top_k": 5, "skills_override": ["Python"]}
    r2 = client.post("/rank", json=what_if)
    assert r2.headers["x-cache"] == "miss"  # not the cached answer for the extracted skills
    assert all(set(j["matched_skills"]) <= {"Python"} for j in r2.json()["jobs"])
    assert client.post("/rank", json=what_if).headers["x-cache"] == "hit"
    r3 = client.post("/rank", json={**what_if, "experience_years": 1})
    assert r3.headers["x-cache"] == "miss"
    assert r3.json()["jobs"][0]["fit"]["experience"]["candidate_years"] == 1


def test_rank_cache_key_function():
    from backend.src.api.cache import rank_cache_key

    base = rank_cache_key("r", "tfidf", 5, None, "v", 10)
    assert base != rank_cache_key("r", "tfidf", 5, None, "v", 10, skills_override=["Python"])
    assert base != rank_cache_key("r", "tfidf", 5, None, "v", 10, experience_years=3)
    assert base != rank_cache_key("r", "tfidf", 5, None, "v", 10, skills_override=[])
    assert (rank_cache_key("r", "tfidf", 5, None, "v", 10, skills_override=["b", "a"])
            == rank_cache_key("r", "tfidf", 5, None, "v", 10, skills_override=["a", "b"]))


# ------------------------------------------------------------------ filters
def test_role_filter(client, small_corpus):
    role = small_corpus["role"].value_counts().index[0]
    needle = role.split()[0].lower()
    body = rank(client, top_k=5, filters={"role": needle})
    assert body["returned_count"] > 0
    assert all(needle in j["role"].lower() for j in body["jobs"])


@pytest.mark.parametrize("band", ["good", "partial"])
def test_min_fit_band_filter(client, band):
    full = rank(client, top_k=50)
    eligible = [j for j in full["jobs"] if BANDS.index(j["fit"]["fit_band"]) >= BANDS.index(band)]
    body = rank(client, top_k=5, filters={"min_fit_band": band})
    assert all(BANDS.index(j["fit"]["fit_band"]) >= BANDS.index(band) for j in body["jobs"])
    assert body["returned_count"] == min(5, max(len(eligible), body["returned_count"]))
    assert [j["rank"] for j in body["jobs"]] == list(range(1, body["returned_count"] + 1))
    scores = [j["score"] for j in body["jobs"]]
    assert scores == sorted(scores, reverse=True)
    if len(eligible) >= 5:
        assert body["returned_count"] == 5


def test_min_fit_band_overfetches_beyond_top_k(client):
    """Few jobs reach 'strong' for an unrelated resume, but the ones that exist are found
    even when they sit far below the first top_k results."""
    text = "Pastry chef and baker with 10 years of experience in French desserts and bread."
    everything = client.post("/rank", json={"resume_text": text, "top_k": 50}).json()["jobs"]
    strong = [j["job_id"] for j in everything if j["fit"]["fit_band"] == "strong"]
    body = client.post("/rank", json={"resume_text": text, "top_k": 3,
                                      "filters": {"min_fit_band": "strong"}}).json()
    assert [j["job_id"] for j in body["jobs"]] == strong[:3]


def test_invalid_band_is_422(client):
    r = client.post("/rank", json={"resume_text": RESUME, "filters": {"min_fit_band": "great"}})
    assert r.status_code == 422


# ------------------------------------------------------------------ /match
def test_match_fit_and_overrides(client):
    jd = "Backend engineer: Python, Django, Docker and Kubernetes. 3 to 8 years of experience."
    r = client.post("/match", json={"resume_text": RESUME, "job_description": jd, "job_title": "Software Engineer"})
    body = r.json()
    fit = body["fit"]
    assert fit["fit_band"] in BANDS
    assert fit["experience"] == {"required_min": 3.0, "required_max": 8.0, "candidate_years": 6.0, "status": "meets"}
    assert fit["components"]["title_similarity"] == 1.0  # "software engineer" opens RESUME

    r2 = client.post("/match", json={"resume_text": RESUME, "job_description": jd, "skills_override": ["python"],
                                     "experience_years": 1.5}).json()
    assert r2["matched_skills"] == ["Python"] and "Docker" in r2["missing_skills"]
    assert r2["fit"]["components"]["skill_coverage"] < fit["components"]["skill_coverage"]
    assert r2["fit"]["experience"]["status"] == "below"
    assert r2["fit"]["components"]["experience_fit"] == pytest.approx(0.5)
    assert r2["fit"]["components"]["title_similarity"] is None  # default "Target Job" title


# ------------------------------------------------------------------ /jobs
def test_jobs_lists_corpus_with_facets(client, tfidf):
    r = client.get("/jobs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == tfidf.total_indexed and body["page"] == 1 and len(body["items"]) == 20
    assert set(body["facets"]) == {"location", "company", "role"}
    for facet in body["facets"].values():
        assert 0 < len(facet) <= 20
        counts = [f["count"] for f in facet]
        assert counts == sorted(counts, reverse=True)
    assert all("," not in f["value"] for f in body["facets"]["location"])  # country only
    assert body["facets"]["location"][0]["count"] == (
        tfidf.meta["location"].str.rsplit(",", n=1).str[-1].str.strip().value_counts().iloc[0])
    item = body["items"][0]
    assert item["posting_count"] >= 1 and isinstance(item["skills"], list)


def test_jobs_pagination(client, tfidf):
    p1 = client.get("/jobs", params={"page_size": 7}).json()
    p2 = client.get("/jobs", params={"page_size": 7, "page": 2}).json()
    ids1, ids2 = [i["job_id"] for i in p1["items"]], [i["job_id"] for i in p2["items"]]
    assert len(ids1) == len(ids2) == 7 and not set(ids1) & set(ids2)
    last = client.get("/jobs", params={"page_size": 100, "page": 1000}).json()
    assert last["items"] == [] and last["total"] == tfidf.total_indexed
    assert client.get("/jobs", params={"page_size": 101}).status_code == 422


def test_jobs_search_and_filters(client, tfidf):
    body = client.get("/jobs", params={"q": "PYTHON", "page_size": 100}).json()
    assert body["total"] > 0
    for item in body["items"]:
        blob = " ".join([item["title"], item["role"] or "", item["company"] or "", *item["skills"]]).lower()
        assert "python" in blob
    meta = tfidf.meta
    country = meta["location"].iloc[0].rsplit(",", 1)[-1].strip()
    loc = client.get("/jobs", params={"location": country.lower(), "page_size": 100}).json()
    assert loc["total"] == int(meta["location"].str.lower().str.contains(country.lower(), regex=False).sum())
    assert [f["value"] for f in loc["facets"]["location"]] == [country] or all(
        country.lower() in i["location"].lower() for i in loc["items"])
    company = meta["company"].iloc[0]
    by_company = client.get("/jobs", params={"company": company[:5]}).json()
    assert by_company["total"] >= 1
    assert all(company[:5].lower() in i["company"].lower() for i in by_company["items"])
    role = meta["role"].iloc[0]
    assert all(role.lower() in i["role"].lower()
               for i in client.get("/jobs", params={"role": role}).json()["items"])
    none = client.get("/jobs", params={"q": "zzzz-no-such-job"}).json()
    assert none["total"] == 0 and none["items"] == [] and none["facets"]["role"] == []


def test_jobs_is_fast(client):
    client.get("/jobs")  # build the catalog
    t0 = time.perf_counter()
    for q in ("engineer", "python", "manager", None, "data"):
        assert client.get("/jobs", params={"q": q} if q else {}).status_code == 200
    assert (time.perf_counter() - t0) / 5 < 0.25


# ------------------------------------------------------------------ /jobs/{id}
def test_job_detail_spans(client, tfidf):
    job_id = tfidf.meta.loc[tfidf.meta["skills"].map(len).idxmax(), "job_id"]  # skills from listed + description
    r = client.get(f"/jobs/{job_id}")
    assert r.status_code == 200
    d = r.json()
    assert d["job_id"] == job_id and len(d["description"]) > 50
    assert d["skill_spans"], "expected at least one highlighted skill"
    from backend.src.nlp.skill_extractor import get_skill_extractor

    taxonomy = get_skill_extractor().taxonomy
    for span in d["skill_spans"]:
        assert span["skill"] in d["skills"]
        assert 0 <= span["start"] < span["end"] <= len(d["description"])
        surface = d["description"][span["start"]:span["end"]].lower()
        assert taxonomy.get(surface) == span["skill"] or "/" in surface or surface.startswith(".")


def test_job_detail_unknown_is_404(client):
    assert client.get("/jobs/does-not-exist").status_code == 404


def test_job_detail_resolves_collapsed_duplicate(client, tfidf):
    from backend.src.ranking.corpus import _content_key

    raw = pd.read_parquet(get_settings().jobs_path, columns=["job_id", "title", "description"]).head(4000)
    raw["key"] = [_content_key(t, d) for t, d in zip(raw["title"], raw["description"])]
    reps = set(tfidf.meta["job_id"])
    rep_by_key = {k: j for j, k in zip(raw["job_id"], raw["key"]) if j in reps}
    dup = next((j, rep_by_key[k]) for j, k in zip(raw["job_id"], raw["key"]) if j not in reps and k in rep_by_key)
    d = client.get(f"/jobs/{dup[0]}").json()
    assert d["job_id"] == dup[1]


def test_skill_spans_agree_with_extraction():
    import json

    from backend.src.nlp.skill_audit import GOLD_PATH
    from backend.src.nlp.skill_extractor import get_skill_extractor

    ext = get_skill_extractor()
    sentences = json.loads(GOLD_PATH.read_text(encoding="utf-8"))["sentences"]
    for s in sentences:
        spans = ext.skill_spans(s["text"])
        assert sorted({sk for sk, _, _ in spans}) == ext.extract_skills(s["text"])
    text = "Python developer. Strong Python and SQL; CI/CD with Docker."
    spans = ext.skill_spans(text)
    assert [text[a:b] for sk, a, b in spans if sk == "Python"] == ["Python", "Python"]
    assert any(text[a:b] == "CI/CD" for _, a, b in spans)


# ------------------------------------------------------------------ /insights/gaps
def test_gaps(client):
    t0 = time.perf_counter()
    r = client.post("/insights/gaps", json={"resume_text": RESUME, "top_n": 20})
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["analyzed_jobs"] == 20 and "Python" in body["current_skills"]
    gaps = body["gaps"]
    assert 0 < len(gaps) <= 15
    keys = [(-g["unlocks"], -g["job_count"]) for g in gaps]
    assert keys == sorted(keys)
    for g in gaps:
        assert g["skill"] not in body["current_skills"]
        assert 0 <= g["unlocks"] <= g["job_count"] <= 20
        assert g["share"] == pytest.approx(g["job_count"] / 20, abs=1e-3)
        assert 1 <= len(g["example_job_ids"]) <= min(5, g["job_count"])
    assert elapsed < 1.5


def test_gaps_unlocks_match_rank_what_if(client):
    """'unlocks' must equal what /rank reports when the skill is actually added."""
    body = client.post("/insights/gaps", json={"resume_text": RESUME, "top_n": 10}).json()
    base = rank(client, top_k=10)
    gap = body["gaps"][0]
    after = rank(client, top_k=10, skills_override=body["current_skills"] + [gap["skill"]])
    improved = sum(BANDS.index(a["fit"]["fit_band"]) > BANDS.index(b["fit"]["fit_band"])
                   for a, b in zip(after["jobs"], base["jobs"]))
    assert improved == gap["unlocks"]


def test_gaps_respects_overrides(client):
    body = client.post("/insights/gaps", json={"resume_text": RESUME, "skills_override": ["sql"],
                                               "experience_years": 2, "top_n": 5}).json()
    assert body["current_skills"] == ["SQL"]
    assert all(g["skill"] != "SQL" for g in body["gaps"])
    assert client.post("/insights/gaps", json={"resume_text": RESUME, "top_n": 4}).status_code == 422
    assert client.post("/insights/gaps", json={"resume_text": RESUME, "model": "faiss"}).status_code == 422


# ------------------------------------------------------------------ /resume/review
def test_review_good_resume(client):
    r = client.post("/resume/review", json={"resume_text": GOOD_RESUME})
    assert r.status_code == 200
    body = r.json()
    checks = {c["id"]: c for c in body["checks"]}
    assert set(checks) == {"has_contact", "sections", "quantified_achievements", "action_verbs", "length",
                           "skills_count"}
    assert all(c["status"] == "pass" for c in checks.values()), checks
    assert body["score"] == 100


def test_review_weak_resume(client):
    weak = ("John Smith\nResponsible for sales.\nResponsible for customer calls and emails.\n"
            "Responsible for the filing system and records.\nHelped with the office move to the new site.")
    body = client.post("/resume/review", json={"resume_text": weak}).json()
    checks = {c["id"]: c for c in body["checks"]}
    assert checks["has_contact"]["status"] == "fail"
    assert checks["sections"]["status"] == "fail"
    assert checks["action_verbs"]["status"] == "fail" and "Responsible for" in checks["action_verbs"]["detail"]
    assert checks["length"]["status"] == "fail"
    assert checks["quantified_achievements"]["status"] == "fail"
    assert body["score"] < 30
    assert client.post("/resume/review", json={"resume_text": weak}).json() == body  # deterministic


def test_review_flattened_text_and_years_are_not_phones():
    from backend.src.matching.review import check_contact, check_sections

    flat = "JANE DOE jane@x.io EXPERIENCE Engineer 2015 - 2019 EDUCATION BSc SKILLS Python"
    assert check_contact(flat).status == "warn"  # email only: the year range is not a phone number
    assert check_sections(flat).status == "pass"
    assert check_contact("Call +44 20 7946 0958").status == "warn"


# ------------------------------------------------------------------ /admin/stats
def test_admin_stats_local_mode(client):
    for engine, up in (("tfidf", True), ("tfidf", False), ("lgbm", True), (None, True)):
        payload = {"job_id": "J1", "thumbs_up": up, **({"engine": engine} if engine else {})}
        assert client.post("/feedback", json=payload).status_code == 200
    client.post("/rank", json={"resume_text": RESUME, "top_k": 3})
    client.post("/rank", json={"resume_text": RESUME, "top_k": 3})
    r = client.get("/admin/stats")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["feedback_total"] == 4 and s["thumbs_up_rate"] == 0.75
    assert s["feedback_by_engine"]["tfidf"] == {"total": 2, "up_rate": 0.5}
    assert s["feedback_by_engine"]["lgbm"] == {"total": 1, "up_rate": 1.0}
    assert s["feedback_by_engine"]["unknown"]["total"] == 1
    assert len(s["feedback_last_7d"]) == 7 and s["feedback_last_7d"][-1]["count"] == 4
    assert s["rank_cache_hits"] == 1 and s["rank_cache_misses"] == 1
    assert s["requests_total"] >= 6 and s["uptime_s"] >= 0
    assert s["engines"] == ["tfidf"] and s["total_jobs_indexed"] > 0


def test_admin_requires_admin_key(tfidf, tmp_path, monkeypatch):
    with make_client(tfidf, tmp_path, monkeypatch, MATCHER_API_KEYS='["user-key"]',
                     MATCHER_ADMIN_API_KEYS='["admin-key"]') as c:
        assert c.get("/admin/stats").status_code == 401  # no key at all
        assert c.get("/admin/stats", headers={"X-API-Key": "user-key"}).status_code == 403
        assert c.get("/admin/stats", headers={"X-API-Key": "admin-key"}).status_code == 200
        assert c.get("/jobs", headers={"X-API-Key": "admin-key"}).status_code == 200  # admin keys are API keys


def test_admin_forbidden_when_auth_on_without_admin_keys(tfidf, tmp_path, monkeypatch):
    with make_client(tfidf, tmp_path, monkeypatch, MATCHER_API_KEYS='["user-key"]') as c:
        assert c.get("/admin/stats", headers={"X-API-Key": "user-key"}).status_code == 403


def test_admin_keys_without_general_auth(tfidf, tmp_path, monkeypatch):
    with make_client(tfidf, tmp_path, monkeypatch, MATCHER_ADMIN_API_KEYS='["admin-key"]') as c:
        assert c.get("/jobs").status_code == 200  # general auth stays off
        assert c.get("/admin/stats").status_code == 403
        assert c.get("/admin/stats", headers={"X-API-Key": "admin-key"}).status_code == 200


def test_admin_stats_reports_benchmarks(client, monkeypatch, tmp_path):
    from backend.src.api import v2

    path = tmp_path / "bench.json"
    path.write_text('{"engines": ["tfidf"]}', encoding="utf-8")
    monkeypatch.setattr(v2, "BENCHMARKS_PATH", path)
    assert client.get("/admin/stats").json()["benchmarks"] == {"engines": ["tfidf"]}
    monkeypatch.setattr(v2, "BENCHMARKS_PATH", tmp_path / "missing.json")
    assert client.get("/admin/stats").json()["benchmarks"] is None
