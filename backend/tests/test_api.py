"""API tests against a TF-IDF-only registry (fast, no model download)."""

import pytest
from fastapi.testclient import TestClient

from backend.src.config import get_settings
from backend.src.engines import EngineRegistry
from backend.tests.conftest import RESUME


@pytest.fixture
def client(tfidf, tmp_path, monkeypatch):
    monkeypatch.setenv("MATCHER_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    from backend.src.api.main import create_app

    reg = EngineRegistry(engines={"tfidf": tfidf}, errors={"faiss": "not built"}, default="tfidf")
    with TestClient(create_app(reg)) as c:
        yield c
    get_settings.cache_clear()


def test_health(client):
    live = client.get("/health/live")
    assert live.status_code == 200
    r = client.get("/health/ready").json()
    assert r["status"] == "degraded" and r["engines"] == ["tfidf"] and r["total_jobs_indexed"] > 0
    assert "x-request-id" in live.headers


def test_root_redirects_to_docs(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/docs"


def test_engines(client):
    assert client.get("/engines").json() == {"default": "tfidf", "available": ["tfidf"],
                                              "unavailable": {"faiss": "not built"}}


def test_match(client):
    r = client.post("/match", json={"resume_text": RESUME, "job_description": "Python engineer with Docker"})
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["score"] <= 100 and "Python" in body["matched_skills"]


def test_match_unavailable_engine_is_422(client):
    r = client.post("/match", json={"resume_text": "x", "job_description": "y", "model": "faiss"})
    assert r.status_code == 422 and "not available" in r.json()["detail"]


def test_match_unknown_engine_is_422(client):
    r = client.post("/match", json={"resume_text": "x", "job_description": "y", "model": "bert"})
    assert r.status_code == 422


def test_text_length_limit(client):
    r = client.post("/match", json={"resume_text": "a" * (get_settings().max_text_chars + 1),
                                    "job_description": "y"})
    assert r.status_code == 422


def test_rank(client):
    r = client.post("/rank", json={"resume_text": RESUME, "top_k": 4})
    body = r.json()
    assert r.status_code == 200 and body["returned_count"] == 4 and body["engine"] == "tfidf"
    job = body["jobs"][0]
    assert {"posting_count", "matched_skills", "missing_skills", "explanation"} <= set(job)


def test_rank_with_filter(client, small_corpus):
    loc = small_corpus["location"].value_counts().index[0].split(",")[0]
    body = client.post("/rank", json={"resume_text": RESUME, "top_k": 3, "filters": {"location": loc}}).json()
    assert body["returned_count"] == 3
    assert all(loc.lower() in j["location"].lower() for j in body["jobs"])


def test_rank_top_k_bounds(client):
    assert client.post("/rank", json={"resume_text": RESUME, "top_k": 0}).status_code == 422
    assert client.post("/rank", json={"resume_text": RESUME, "top_k": 51}).status_code == 422


def test_parse_text(client):
    r = client.post("/parse", data={"text": "Data analyst skilled in SQL and Tableau"})
    assert r.status_code == 200 and "SQL" in r.json()["skills"]


def test_parse_docx_upload(client, docx_bytes):
    r = client.post("/parse", files={"file": ("resume.docx", docx_bytes)})
    assert r.status_code == 200 and "Python" in r.json()["skills"]


def test_parse_traversal_filename_writes_nothing(client, docx_bytes, tmp_path):
    r = client.post("/parse", files={"file": ("../../evil.docx", docx_bytes)})
    assert r.status_code == 200
    assert not (tmp_path.parent / "evil.docx").exists()


def test_parse_oversized_upload(client):
    big = b"%PDF" + b"0" * (get_settings().max_upload_bytes + 10)
    assert client.post("/parse", files={"file": ("big.pdf", big)}).status_code == 413


def test_parse_legacy_doc(client):
    r = client.post("/parse", files={"file": ("old.doc", b"\xd0\xcf\x11\xe0" + b"\0" * 64)})
    assert r.status_code == 415


def test_parse_corrupt_pdf(client):
    assert client.post("/parse", files={"file": ("bad.pdf", b"%PDF-1.4 garbage")}).status_code == 422


def test_parse_requires_input(client):
    assert client.post("/parse").status_code == 400


def test_feedback_hashes_resume_id(client, tmp_path):
    r = client.post("/feedback", json={"job_id": "J1", "resume_id": "alice-resume", "thumbs_up": True})
    assert r.status_code == 200 and r.json()["id"] >= 1
    rows = client.app.state.feedback_store.recent()
    assert len(rows) == 1
    row = rows[0]
    assert row.job_id == "J1" and row.thumbs_up is True and row.ts is not None
    assert row.resume_hash != "alice-resume" and len(row.resume_hash) == 16
    assert (tmp_path / "logs" / "feedback.db").exists()  # SQLite default, no server needed


def test_cors_not_wildcard(client):
    r = client.options("/match", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") != "*"


def test_parse_scanned_pdf_is_422_with_guidance(client):
    from backend.tests.test_pipeline import _blank_pdf

    r = client.post("/parse", files={"file": ("scan.pdf", _blank_pdf())})
    assert r.status_code == 422 and "no selectable text" in r.json()["detail"]
