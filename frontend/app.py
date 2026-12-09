"""
Streamlit UI for the Resume-to-Job Matcher.

A thin client: every operation goes through the FastAPI backend at API_URL, so
models are loaded once (in the API) and this container needs no ML libraries.

Run:  API_URL=http://localhost:8000 streamlit run frontend/app.py
Set API_KEY when the API requires one (MATCHER_API_KEYS); it is sent as X-API-Key.
"""

import html
import json
import os
import time
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
TIMEOUT = float(os.environ.get("API_TIMEOUT", "30"))
API_KEY = os.environ.get("API_KEY", "").strip()
API_HEADERS = {"X-API-Key": API_KEY} if API_KEY else {}
BENCHMARK_JSON = Path(__file__).resolve().parents[1] / "docs" / "benchmark_results.json"
ENGINE_LABELS = {
    "tfidf": "TF-IDF (lexical)",
    "faiss": "Dense semantic (FAISS + MiniLM)",
    "lgbm": "Two-stage: hybrid retrieval + LightGBM re-ranker",
}

st.set_page_config(page_title="Resume-to-Job Matcher", page_icon="🎯", layout="wide")
st.markdown("""
<style>
.pill{padding:3px 10px;border-radius:12px;font-size:13px;margin:0 6px 6px 0;display:inline-block;font-weight:500}
.pill-ok{background:#d4edda;color:#155724}
.pill-miss{background:#f8d7da;color:#721c24}
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ API
class ApiError(RuntimeError):
    pass


def api(method: str, path: str, **kwargs):
    try:
        r = requests.request(method, f"{API_URL}{path}", timeout=TIMEOUT, headers=API_HEADERS, **kwargs)
    except requests.RequestException as e:
        raise ApiError(f"Cannot reach the API at {API_URL}: {e}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ApiError(f"API error {r.status_code}: {detail}")
    return r.json()


@st.cache_data(ttl=30, show_spinner=False)
def get_health():
    return api("GET", "/health/ready")


@st.cache_data(ttl=600, show_spinner=False, max_entries=64)
def parse_text(text: str):
    return api("POST", "/parse", data={"text": text})


@st.cache_data(ttl=600, show_spinner=False, max_entries=32)
def parse_file(name: str, data: bytes):
    return api("POST", "/parse", files={"file": (name, data)})


def pills(skills, cls):
    return "".join(f"<span class='pill {cls}'>{html.escape(s)}</span>" for s in skills)


def _metric_label(m):
    if m.endswith("_minus_tfidf_job_ci"):
        return m[: -len("_minus_tfidf_job_ci")].upper() + " vs tfidf (job-clustered CI)"
    if m.endswith("_minus_tfidf"):
        return m[: -len("_minus_tfidf")].upper() + " vs tfidf"
    return m.upper()


def _fmt_ci(v):
    """[mean, lo, hi] -> 'mean [lo, hi]'; a bare [lo, hi] interval -> '[lo, hi]'."""
    if len(v) == 3:
        return f"{v[0]:.3f} [{v[1]:.3f}, {v[2]:.3f}]"
    if len(v) == 2:
        return f"[{v[0]:.3f}, {v[1]:.3f}]"
    return ", ".join(f"{x:.3f}" for x in v)


# -------------------------------------------------------------- legacy banner
NEW_UI_URL = os.environ.get("NEW_UI_URL", "http://localhost:8501").strip()
st.info(
    "This is the **legacy Streamlit UI**, kept as an internal admin and benchmarks tool. "
    f"The new Nokri web app is the default UI: [{NEW_UI_URL}]({NEW_UI_URL}).",
    icon="ℹ️",
)

# -------------------------------------------------------------- sidebar
st.sidebar.title("🎯 Job Matcher")
def wait_for_api(timeout_s: float = 180.0):
    """The API needs ~30 s to load its models, so wait for it instead of failing on first load."""
    deadline = time.monotonic() + timeout_s
    with st.spinner(f"Waiting for the API at {API_URL} to finish loading models..."):
        while True:
            try:
                return get_health()
            except ApiError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(2)


try:
    health = wait_for_api()
except ApiError as e:
    st.error(str(e))
    st.info("Start the API first: `./run.ps1` (Windows) or `./run.sh`, "
            "or `uvicorn backend.src.api.main:app --port 8000`.")
    st.stop()

engines = health["engines"]
default = health.get("default_engine") or engines[0]
engine = st.sidebar.selectbox("Matching engine", engines, index=engines.index(default),
                              format_func=lambda e: ENGINE_LABELS.get(e, e) + (" (default)" if e == default else ""))
st.sidebar.caption(f"Indexed: {health['total_jobs_indexed']:,} distinct jobs · API v{health['version']}")
for name, why in health.get("unavailable_engines", {}).items():
    st.sidebar.caption(f"⚠️ {name} unavailable: {why}")

nav = st.sidebar.radio("View", ["1-to-1 match & skill gap", "Job recommendations", "Benchmarks"])

st.sidebar.markdown("---")
st.sidebar.subheader("📄 Your resume")
mode = st.sidebar.radio("Input", ["Paste text", "Upload file"], horizontal=True)
parsed = None
try:
    if mode == "Paste text":
        text = st.sidebar.text_area("Resume text", height=180, value=(
            "Senior Software Engineer with 5+ years of experience in Python, REST APIs, FastAPI, "
            "PostgreSQL, Docker, and AWS. Built high-throughput microservices and led agile teams."))
        if text.strip():
            parsed = parse_text(text)
    else:
        up = st.sidebar.file_uploader("PDF, DOCX or TXT (max 2 MB)", type=["pdf", "docx", "txt"])
        if up is not None:
            parsed = parse_file(up.name, up.getvalue())
except ApiError as e:
    st.sidebar.error(str(e))

resume_text = parsed["raw_text"] if parsed else ""
if parsed:
    skills = parsed["skills"]
    st.sidebar.markdown(f"**Detected skills ({len(skills)}):** " + ", ".join(skills[:10]) + ("…" if len(skills) > 10 else ""))
    if parsed.get("experience_years"):
        st.sidebar.caption(f"Experience detected: {parsed['experience_years']:g} years")


# ------------------------------------------------------------- 1-to-1
if nav == "1-to-1 match & skill gap":
    st.header("🎯 Resume vs. job: fit and skill gap")
    col1, col2 = st.columns(2)
    with col1:
        title = st.text_input("Job title", "Senior Backend Python Developer")
        jd = st.text_area("Job description", height=240, value=(
            "We are looking for a Senior Backend Python Developer to architect scalable cloud microservices. "
            "Required: Python, FastAPI, Docker, Kubernetes, AWS, PostgreSQL, Redis, CI/CD. 5+ years experience."))
    with col2:
        if st.button("Evaluate match", type="primary", width="stretch"):
            if not resume_text:
                st.warning("Add a resume in the sidebar first.")
            else:
                try:
                    res = api("POST", "/match", json={"resume_text": resume_text, "job_description": jd,
                                                      "job_title": title, "model": engine})
                except ApiError as e:
                    st.error(str(e))
                else:
                    st.metric(f"Fit score ({engine})", f"{res['score']}/100")
                    st.progress(min(1.0, res["score"] / 100))
                    st.markdown(f"**Summary:** {html.escape(res['explanation'])}")
                    st.markdown(f"**Matched ({len(res['matched_skills'])})**")
                    st.markdown(pills(res["matched_skills"], "pill-ok") or "None detected.", unsafe_allow_html=True)
                    st.markdown(f"**Missing ({len(res['missing_skills'])})**")
                    st.markdown(pills(res["missing_skills"], "pill-miss") or "All detected skills covered.",
                                unsafe_allow_html=True)

# ------------------------------------------------------------- ranking
elif nav == "Job recommendations":
    st.header("🔍 Best-matching jobs")
    c1, c2 = st.columns([1, 2])
    top_k = c1.slider("How many", 5, 25, 10)
    loc = c2.text_input("Location contains (optional)")

    if st.button("Find jobs", type="primary"):
        if not resume_text:
            st.warning("Add a resume in the sidebar first.")
        else:
            body = {"resume_text": resume_text, "top_k": top_k, "model": engine}
            if loc.strip():
                body["filters"] = {"location": loc.strip()}
            try:
                with st.spinner("Ranking jobs…"):
                    st.session_state["ranked"] = api("POST", "/rank", json=body)
            except ApiError as e:
                st.error(str(e))

    ranked = st.session_state.get("ranked")
    if ranked:
        st.success(f"{ranked['returned_count']} jobs from {ranked['total_indexed']:,} ({ranked['engine']})")
        for job in ranked["jobs"]:
            dup = f" · {job['posting_count']} similar postings" if job.get("posting_count", 1) > 1 else ""
            with st.expander(f"#{job['rank']} {job['title']} · {job['company']} ({job['location']}) · "
                             f"{job['score']}/100{dup}", expanded=job["rank"] <= 2):
                st.markdown(html.escape(job["explanation"]))
                if job["matched_skills"]:
                    st.markdown("**Matched:** " + pills(job["matched_skills"], "pill-ok"), unsafe_allow_html=True)
                if job["missing_skills"]:
                    st.markdown("**Missing:** " + pills(job["missing_skills"], "pill-miss"), unsafe_allow_html=True)
                b1, b2, _ = st.columns([3, 3, 4])
                for col, up, label in ((b1, True, "👍 Relevant"), (b2, False, "👎 Not relevant")):
                    if col.button(label, key=f"{'up' if up else 'down'}_{job['job_id']}"):
                        try:
                            api("POST", "/feedback", json={"job_id": job["job_id"], "thumbs_up": up,
                                                           "engine": ranked["engine"]})
                            st.toast("Thanks, feedback recorded.")
                        except ApiError as e:
                            st.error(str(e))

# ----------------------------------------------------------- benchmarks
else:
    st.header("📊 Benchmarks")
    if not BENCHMARK_JSON.exists():
        st.info("No benchmark results yet. Run `python -m backend.scripts.evaluate`.")
    else:
        res = json.loads(BENCHMARK_JSON.read_text())
        st.caption("Means with 95% bootstrap confidence intervals. Generated by backend/scripts/evaluate.py.")
        for bname, b in res["benchmarks"].items():
            st.subheader({"hf_test": "Human-labelled pairs (held-out jobs)",
                          "legacy_locked_100": "Legacy 100-pair set (heuristic labels)"}.get(bname, bname))
            rows = [{"Engine": e, **{_metric_label(m): _fmt_ci(v) for m, v in r.items() if isinstance(v, list)}}
                    for e, r in b["results"].items()]
            st.dataframe(pd.DataFrame(rows).fillna("–"), width="stretch", hide_index=True)
        st.subheader("rank_jobs latency")
        st.dataframe(pd.DataFrame([{"Engine": e, "p50 ms": round(v["p50_ms"], 1), "p95 ms": round(v["p95_ms"], 1)}
                                   for e, v in res["rank_latency"].items()]), hide_index=True)
