"""The end-to-end smoke script, run in-process against a TF-IDF-only app, and the demo sample files."""

import pytest
from fastapi.testclient import TestClient

from backend.scripts.smoke_test import PARSE_SAMPLES, SAMPLES_DIR, HttpResponse, SmokeTest, main
from backend.src.config import get_settings
from backend.src.engines import EngineRegistry
from backend.src.parser.resume_parser import parse_resume_file


@pytest.fixture
def client(tfidf, tmp_path, monkeypatch):
    monkeypatch.setenv("MATCHER_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    from backend.src.api.main import create_app

    reg = EngineRegistry(engines={"tfidf": tfidf}, errors={"faiss": "not built"}, default="tfidf")
    with TestClient(create_app(reg)) as c:
        yield c
    get_settings.cache_clear()


def in_process_transport(client: TestClient):
    def send(method, path, body, headers):
        r = client.request(method, path, content=body, headers=headers)
        return HttpResponse(r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content)

    return send


def run_smoke(client, **kwargs):
    lines = []
    smoke = SmokeTest(transport=in_process_transport(client), out=lines.append, **kwargs)
    return smoke.run(), smoke, lines


def test_smoke_passes_against_tfidf_app(client):
    ok, smoke, lines = run_smoke(client, all_engines=True)
    assert ok, "\n".join(lines)
    by_name = {r.name: r for r in smoke.results}
    assert all(r.status == "PASS" for r in smoke.results), "\n".join(lines)
    for name in PARSE_SAMPLES:
        assert by_name[f"parse {name}"].status == "PASS"
    assert {"health/ready", "engines", "match", "rank tfidf", "feedback", "metrics"} <= set(by_name)
    assert lines[-1].startswith("\nSMOKE TEST PASSED")


def test_smoke_fails_without_api_key(tfidf, tmp_path, monkeypatch):
    monkeypatch.setenv("MATCHER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MATCHER_API_KEYS", '["k1"]')
    get_settings.cache_clear()
    from backend.src.api.main import create_app

    reg = EngineRegistry(engines={"tfidf": tfidf}, errors={}, default="tfidf")
    try:
        with TestClient(create_app(reg)) as c:
            ok, smoke, lines = run_smoke(c)
            assert not ok and any("401" in r.detail for r in smoke.results)
            assert smoke.results[0].status == "PASS"  # health stays public
            ok, _, lines = run_smoke(c, api_key="k1")
            assert ok, "\n".join(lines)
    finally:
        get_settings.cache_clear()


def test_smoke_times_out_when_server_is_down():
    def refuse(method, path, body, headers):
        raise ConnectionRefusedError("connection refused")

    lines = []
    smoke = SmokeTest(transport=refuse, timeout=0.2, poll_interval=0.05, out=lines.append)
    assert smoke.run() is False
    assert smoke.results[0].status == "FAIL" and "not ready" in smoke.results[0].detail


def test_main_exits_1_when_unreachable(capsys):
    assert main(["--base-url", "http://127.0.0.1:9", "--timeout", "0"]) == 1
    assert "FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("path", sorted(p for p in SAMPLES_DIR.iterdir() if p.suffix in (".txt", ".docx", ".pdf")),
                         ids=lambda p: p.name)
def test_sample_files_parse(path):
    parsed = parse_resume_file(path)
    assert len(parsed.skills) >= 3, parsed.skills
    assert len(parsed.raw_text) > 300


def test_sample_formats_agree():
    """The .docx and hand-written .pdf carry the same content as the .txt resume."""
    skills = {ext: set(parse_resume_file(SAMPLES_DIR / f"resume_backend_engineer{ext}").skills)
              for ext in (".txt", ".docx", ".pdf")}
    assert skills[".txt"] == skills[".docx"] == skills[".pdf"]
