"""
Load test for the matcher API with real resumes from
``data/processed/resumes_clean.parquet`` and real postings from
``data/processed/jobs_cleaned.parquet``.

    locust -f loadtest/locustfile.py --host http://localhost:8000              # web UI
    locust -f loadtest/locustfile.py --host http://localhost:8000 --headless \\
           -u 4 -r 4 -t 60s --csv out/run                                         # closed loop, 4 users

Each simulated user picks a resume, ranks jobs, and then checks the match
against one posting, much like the Streamlit client does. Knobs (env vars):

    LOADTEST_ENGINES     comma list of engines to exercise (default "lgbm,faiss")
    LOADTEST_REPEAT      probability a user reuses its previous resume, which hits the
                         server's query-embedding cache (default 0.3); every other resume
                         gets a unique suffix so it is a guaranteed cache miss
    LOADTEST_WAIT        think time in seconds between tasks (default 0 = closed loop)
    LOADTEST_RESUMES     number of resumes to sample from (default 1000)
    LOADTEST_SAMPLES     if set, append one CSV line per request (end time, name, ms, ok) to
                         this file; loadtest/run_matrix.py computes its percentiles from it
"""

import atexit
import os
import random
import time
import uuid
from pathlib import Path

import pandas as pd
from locust import FastHttpUser, constant, events, task

ROOT = Path(__file__).resolve().parents[1]
ENGINES = [e.strip() for e in os.getenv("LOADTEST_ENGINES", "lgbm,faiss").split(",") if e.strip()]
REPEAT = float(os.getenv("LOADTEST_REPEAT", "0.3"))
WAIT = float(os.getenv("LOADTEST_WAIT", "0"))
N_RESUMES = int(os.getenv("LOADTEST_RESUMES", "1000"))
MAX_CHARS = 50_000  # MATCHER_MAX_TEXT_CHARS default


def _load():
    res = pd.read_parquet(ROOT / "data" / "processed" / "resumes_clean.parquet", columns=["raw_text"])
    resumes = [t[:MAX_CHARS - 32] for t in res["raw_text"].astype(str) if t.strip()][:N_RESUMES]
    jobs = pd.read_parquet(ROOT / "data" / "processed" / "jobs_cleaned.parquet", columns=["title", "description"])
    jobs = jobs.drop_duplicates("description").head(2000)
    return resumes, list(zip(jobs["title"].astype(str), jobs["description"].astype(str).str[:MAX_CHARS]))


RESUMES, JOBS = _load()

_samples_path = os.getenv("LOADTEST_SAMPLES")
if _samples_path:
    _samples = open(_samples_path, "a", buffering=1)
    atexit.register(_samples.close)

    @events.request.add_listener
    def _record(name, response_time, exception, **_):
        _samples.write(f"{time.time():.3f},{name},{response_time:.1f},{0 if exception else 1}\n")


def _fresh_resume() -> str:
    """A resume the server has not cached yet. The pool is small next to the server's query cache, so
    without the unique suffix later runs against the same server would mostly hit the cache. Resumes
    are far longer than the 256-token encoder limit, so the suffix does not change the encoding work."""
    return f"{random.choice(RESUMES)}\nref {uuid.uuid4().hex[:12]}"


class MatcherUser(FastHttpUser):
    wait_time = constant(WAIT)

    def on_start(self):
        self.resume = _fresh_resume()

    def _next_resume(self) -> str:
        if random.random() >= REPEAT:
            self.resume = _fresh_resume()
        return self.resume

    @task(3)
    def rank(self):
        engine = random.choice(ENGINES)
        payload = {"resume_text": self._next_resume(), "top_k": 10, "model": engine}
        with self.client.post("/rank", json=payload, name=f"/rank [{engine}]", catch_response=True) as r:
            if r.status_code != 200 or not r.json().get("jobs"):
                r.failure(f"status {r.status_code}")

    @task(1)
    def match(self):
        engine = random.choice(ENGINES)
        title, desc = random.choice(JOBS)
        payload = {"resume_text": self.resume, "job_description": desc, "job_title": title, "model": engine}
        with self.client.post("/match", json=payload, name=f"/match [{engine}]", catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"status {r.status_code}")
