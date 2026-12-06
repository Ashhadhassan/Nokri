"""
End-to-end smoke check of a running Resume-to-Job Matcher API.

    python -m backend.scripts.smoke_test --base-url http://localhost:8000 [--api-key KEY]
                                         [--timeout 120] [--all-engines]

Waits for /health/ready, then exercises /engines, /parse (the sample resumes in
data/samples as .txt, .docx and .pdf), /match, /rank, /feedback and /metrics.
Prints one PASS/FAIL/SKIP line per check with its latency and exits 1 if any
check fails. The API key comes from --api-key or the API_KEY env var.

Standard library only, so it runs anywhere Python 3.9+ does. The checks talk to
the server through a small transport callable, so tests can run them in-process
against FastAPI's TestClient (see backend/tests/test_smoke_script.py).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Tuple

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"
PARSE_SAMPLES = ("resume_backend_engineer.txt", "resume_backend_engineer.docx", "resume_backend_engineer.pdf",
                 "resume_data_analyst.txt", "resume_registered_nurse.txt")
MATCH_RESUME = "resume_backend_engineer.txt"
MATCH_JOB = "job_backend_engineer.txt"
RANK_TOP_K = 5

# Used when data/samples is not shipped (the API Docker image only copies backend/ and data/processed/).
FALLBACK_RESUME = (
    "Backend engineer with 7 years of experience building REST APIs in Python with Django and FastAPI. "
    "Skills: Python, Django, FastAPI, PostgreSQL, Redis, SQL, Docker, Kubernetes, Amazon Web Services, Git, Linux."
)
FALLBACK_JOB = (
    "Backend Software Engineer. Build REST APIs in Python (FastAPI or Django), model data in PostgreSQL, "
    "use Redis, ship with Docker and Kubernetes on Amazon Web Services. 4+ years of experience."
)


@dataclass
class HttpResponse:
    status: int
    headers: Mapping[str, str]  # keys lower-cased
    body: bytes

    def json(self):
        return json.loads(self.body.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


# (method, path, body, headers) -> HttpResponse. Raises OSError when the server can't be reached.
Transport = Callable[[str, str, Optional[bytes], Dict[str, str]], HttpResponse]


def urllib_transport(base_url: str, request_timeout: float = 60.0) -> Transport:
    base = base_url.rstrip("/")
    # On Windows "localhost" resolves to ::1 first; uvicorn's default bind is IPv4 only, so every
    # request would wait ~2 s for the IPv6 attempt to fail and skew the latencies we report.
    parts = urllib.parse.urlsplit(base)
    if parts.hostname == "localhost":
        base = urllib.parse.urlunsplit(parts._replace(netloc=parts.netloc.replace("localhost", "127.0.0.1", 1)))

    def send(method: str, path: str, body: Optional[bytes], headers: Dict[str, str]) -> HttpResponse:
        req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=request_timeout) as resp:
                return HttpResponse(resp.status, _lower(resp.headers.items()), resp.read())
        except urllib.error.HTTPError as e:  # non-2xx still carries a useful body
            return HttpResponse(e.code, _lower((e.headers or {}).items()), e.read() or b"")

    return send


def _lower(items) -> Dict[str, str]:
    return {k.lower(): v for k, v in items}


def encode_multipart(fields: Mapping[str, str], files: Mapping[str, Tuple[str, bytes, str]]) -> Tuple[bytes, str]:
    """multipart/form-data body and its content type. ``files`` maps field -> (filename, bytes, mime)."""
    boundary = uuid.uuid4().hex
    out = bytearray()
    for name, value in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        out += value.encode("utf-8") + b"\r\n"
    for name, (filename, data, mime) in files.items():
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {mime}\r\n\r\n").encode()
        out += data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


MIME = {
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class CheckFailed(Exception):
    pass


class Skip(Exception):
    pass


@dataclass
class Result:
    name: str
    status: str  # PASS, FAIL or SKIP
    ms: float
    detail: str = ""


@dataclass
class SmokeTest:
    transport: Transport
    api_key: Optional[str] = None
    timeout: float = 120.0
    all_engines: bool = False
    samples_dir: Path = SAMPLES_DIR
    poll_interval: float = 1.0
    out: Callable[[str], None] = print
    results: List[Result] = field(default_factory=list)
    # State shared between checks
    engines: List[str] = field(default_factory=list)
    default_engine: Optional[str] = None
    first_job_id: Optional[str] = None
    first_job_engine: Optional[str] = None

    # ---------------------------------------------------------------- plumbing
    def call(self, method: str, path: str, *, json_body=None, multipart=None) -> HttpResponse:
        headers = {"Accept": "application/json", "X-Request-ID": f"smoke-{uuid.uuid4().hex[:12]}"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        body = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif multipart is not None:
            body, headers["Content-Type"] = encode_multipart(*multipart)
        return self.transport(method, path, body, headers)

    def expect_ok(self, resp: HttpResponse, what: str):
        if resp.status == 401:
            raise CheckFailed(f"{what}: 401 unauthorized (pass --api-key or set API_KEY)")
        if resp.status != 200:
            raise CheckFailed(f"{what}: HTTP {resp.status}: {resp.text[:200]}")
        try:
            return resp.json()
        except ValueError as e:
            raise CheckFailed(f"{what}: response is not JSON") from e

    def run_check(self, name: str, fn: Callable[[], str]) -> bool:
        t0 = time.perf_counter()
        try:
            detail, status = fn() or "", "PASS"
        except Skip as e:
            detail, status = str(e), "SKIP"
        except CheckFailed as e:
            detail, status = str(e), "FAIL"
        except OSError as e:  # connection refused, reset, timeout
            detail, status = f"request failed: {e}", "FAIL"
        except Exception as e:  # an unexpected response shape is a failure, not a crash
            detail, status = f"{type(e).__name__}: {e}", "FAIL"
        ms = (time.perf_counter() - t0) * 1000
        self.results.append(Result(name, status, ms, detail))
        self.out(f"{status:<4}  {name:<34} {ms:>8.0f} ms  {detail}".rstrip())
        return status != "FAIL"

    def sample(self, name: str) -> Optional[Path]:
        path = self.samples_dir / name
        return path if path.is_file() else None

    def sample_text(self, name: str, fallback: str) -> str:
        path = self.sample(name)
        return path.read_text(encoding="utf-8") if path else fallback

    # ------------------------------------------------------------------ checks
    def check_ready(self) -> str:
        deadline = time.monotonic() + self.timeout
        last = "no response"
        while True:
            try:
                resp = self.call("GET", "/health/ready")
                if resp.status == 200:
                    body = resp.json()
                    if body.get("status") in ("ok", "degraded") and body.get("engines"):
                        self.default_engine = body.get("default_engine")
                        extra = f", unavailable: {sorted(body['unavailable_engines'])}" \
                            if body.get("unavailable_engines") else ""
                        return (f"status={body['status']} engines={body['engines']} "
                                f"jobs={body.get('total_jobs_indexed')}{extra}")
                    last = f"status={body.get('status')} engines={body.get('engines')}"
                else:
                    last = f"HTTP {resp.status}"
            except (OSError, ValueError) as e:
                last = str(e)
            if time.monotonic() >= deadline:
                raise CheckFailed(f"not ready after {self.timeout:.0f}s ({last})")
            time.sleep(self.poll_interval)

    def check_engines(self) -> str:
        body = self.expect_ok(self.call("GET", "/engines"), "/engines")
        available = body.get("available") or []
        if not available:
            raise CheckFailed("no engines available")
        if body.get("default") not in available:
            raise CheckFailed(f"default engine {body.get('default')!r} not in {available}")
        self.engines, self.default_engine = list(available), body["default"]
        return f"default={body['default']} available={available}"

    def check_parse_file(self, filename: str) -> str:
        path = self.sample(filename)
        if path is None:
            if not filename.endswith(".txt"):
                raise Skip(f"{filename} not found in {self.samples_dir}")
            data, label = FALLBACK_RESUME.encode("utf-8"), "built-in text"
        else:
            data, label = path.read_bytes(), path.name
        mime = MIME.get(Path(filename).suffix, "application/octet-stream")
        resp = self.call("POST", "/parse", multipart=({}, {"file": (filename, data, mime)}))
        body = self.expect_ok(resp, f"/parse {filename}")
        skills = body.get("skills") or []
        if len(skills) < 3:
            raise CheckFailed(f"only {len(skills)} skills extracted from {label}: {skills}")
        return f"{len(skills)} skills, e.g. {', '.join(skills[:4])}"

    def check_parse_text(self) -> str:
        resp = self.call("POST", "/parse", multipart=({"text": FALLBACK_RESUME}, {}))
        body = self.expect_ok(resp, "/parse text")
        if not body.get("skills"):
            raise CheckFailed("no skills extracted from pasted text")
        return f"{len(body['skills'])} skills"

    def check_match(self) -> str:
        payload = {
            "resume_text": self.sample_text(MATCH_RESUME, FALLBACK_RESUME),
            "job_description": self.sample_text(MATCH_JOB, FALLBACK_JOB),
            "job_title": "Backend Software Engineer",
        }
        body = self.expect_ok(self.call("POST", "/match", json_body=payload), "/match")
        score = body.get("score")
        if not isinstance(score, (int, float)) or not 0 <= score <= 100:
            raise CheckFailed(f"score out of range: {score!r}")
        if not body.get("matched_skills"):
            raise CheckFailed("matched_skills is empty")
        return f"score={score:.1f} matched={len(body['matched_skills'])} missing={len(body.get('missing_skills', []))}"

    def check_rank(self, engine: Optional[str]) -> str:
        payload = {"resume_text": self.sample_text(MATCH_RESUME, FALLBACK_RESUME), "top_k": RANK_TOP_K}
        if engine:
            payload["model"] = engine
        resp = self.call("POST", "/rank", json_body=payload)
        body = self.expect_ok(resp, f"/rank {engine or 'default'}")
        jobs = body.get("jobs") or []
        if len(jobs) != RANK_TOP_K or body.get("returned_count") != RANK_TOP_K:
            raise CheckFailed(f"expected {RANK_TOP_K} jobs, got {len(jobs)} (returned_count={body.get('returned_count')})")
        if engine and body.get("engine") != engine:
            raise CheckFailed(f"asked for engine {engine}, served by {body.get('engine')}")
        scores = [j["score"] for j in jobs]
        if any(a < b for a, b in zip(scores, scores[1:])):
            raise CheckFailed(f"jobs not ordered by score: {scores}")
        if [j["rank"] for j in jobs] != list(range(1, RANK_TOP_K + 1)):
            raise CheckFailed(f"ranks are not 1..{RANK_TOP_K}: {[j['rank'] for j in jobs]}")
        if self.first_job_id is None:
            self.first_job_id, self.first_job_engine = jobs[0]["job_id"], body.get("engine")
        cache = resp.headers.get("x-cache")
        top = jobs[0]
        return (f"engine={body.get('engine')} top='{top['title'][:40]}' score={top['score']:.1f}"
                + (f" cache={cache}" if cache else ""))

    def check_feedback(self) -> str:
        if self.first_job_id is None:
            raise Skip("no job id (rank failed)")
        payload = {"job_id": str(self.first_job_id), "resume_id": "smoke-test", "thumbs_up": True,
                   "notes": "automated smoke test"}
        if self.first_job_engine in ("tfidf", "faiss", "lgbm"):
            payload["engine"] = self.first_job_engine
        body = self.expect_ok(self.call("POST", "/feedback", json_body=payload), "/feedback")
        if body.get("status") != "recorded":
            raise CheckFailed(f"unexpected response: {body}")
        return f"id={body.get('id')}"

    def check_metrics(self) -> str:
        resp = self.call("GET", "/metrics")
        if resp.status == 404:
            raise Skip("metrics disabled (MATCHER_METRICS_ENABLED=false)")
        if resp.status != 200:
            raise CheckFailed(f"HTTP {resp.status}")
        if "matcher_http_requests_total" not in resp.text:
            raise CheckFailed("matcher_http_requests_total not in output")
        return f"{len(resp.text.splitlines())} lines"

    # --------------------------------------------------------------------- run
    def run(self) -> bool:
        if not self.run_check("health/ready", self.check_ready):
            self.summary()
            return False  # nothing else can pass
        self.run_check("engines", self.check_engines)
        for name in PARSE_SAMPLES:
            self.run_check(f"parse {name}", lambda n=name: self.check_parse_file(n))
        self.run_check("parse pasted text", self.check_parse_text)
        self.run_check("match", self.check_match)
        self.run_check(f"rank default ({self.default_engine or '?'})", lambda: self.check_rank(None))
        if self.all_engines:
            for engine in self.engines:
                self.run_check(f"rank {engine}", lambda e=engine: self.check_rank(e))
        self.run_check("feedback", self.check_feedback)
        self.run_check("metrics", self.check_metrics)
        return self.summary()

    def summary(self) -> bool:
        counts = {s: sum(r.status == s for r in self.results) for s in ("PASS", "FAIL", "SKIP")}
        ok = counts["FAIL"] == 0
        self.out(f"\n{'SMOKE TEST PASSED' if ok else 'SMOKE TEST FAILED'}: "
                 f"{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
        return ok


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="End-to-end smoke check of a running matcher API.")
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--api-key", default=os.environ.get("API_KEY") or None,
                    help="Sent as X-API-Key (default: $API_KEY)")
    ap.add_argument("--timeout", type=float, default=120.0, help="Seconds to wait for /health/ready")
    ap.add_argument("--all-engines", action="store_true", help="Also run /rank with every available engine")
    ap.add_argument("--samples-dir", type=Path, default=SAMPLES_DIR)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # job titles may not fit a legacy Windows console code page
        sys.stdout.reconfigure(errors="replace")

    print(f"Smoke testing {args.base_url} (auth {'on' if args.api_key else 'off'})")
    smoke = SmokeTest(transport=urllib_transport(args.base_url), api_key=args.api_key, timeout=args.timeout,
                      all_engines=args.all_engines, samples_dir=args.samples_dir)
    return 0 if smoke.run() else 1


if __name__ == "__main__":
    sys.exit(main())
