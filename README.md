# 🎯 Resume-to-Job Matcher

Scores how well a resume fits a job (0–100), ranks the best-matching jobs from an indexed corpus, and explains the result as matched and missing skills.

There are three interchangeable engines:

| Engine | How it works |
|---|---|
| `tfidf` | TF-IDF (1–2 grams) cosine similarity. **Default**: best on the human-labelled benchmark. |
| `faiss` | `all-MiniLM-L6-v2` sentence embeddings + FAISS inner-product search. |
| `lgbm` | Hybrid retrieval (TF-IDF ∪ FAISS candidates) followed by a LightGBM LambdaRank re-ranker on 8 pairwise features, with Platt-calibrated scores. |

The system runs on 1 CPU and needs less than 1 GB of RAM.

---

## Benchmarks

Full results, with 95% bootstrap confidence intervals, are in [`docs/benchmark_results.md`](docs/benchmark_results.md). Regenerate them with `python -m backend.scripts.evaluate`.

| Engine | NDCG@5 (human labels) | MRR (Good Fit) | `rank_jobs` p50 / p95 |
|---|---|---|---|
| random ordering (floor) | 0.662 [0.630–0.692] | 0.466 [0.421–0.513] | n/a |
| **tfidf** (default) | 0.721 [0.693–0.750] | 0.540 [0.490–0.588] | 4 / 6 ms |
| faiss | 0.698 [0.666–0.728] | 0.510 [0.463–0.559] | 71 / 86 ms |
| lgbm | 0.688 [0.654–0.722] | 0.480 [0.431–0.525] | 93 / 108 ms |

222 resume queries from the human-labelled test split. Latency is `rank_jobs` end to end on a CPU-only developer laptop, over the 337-job index, with a cold query cache.

**How to read these numbers**
- The primary benchmark is the human-labelled [resume-job-description-fit](https://huggingface.co/datasets/cnamuangtoun/resume-job-description-fit) test split. Each query is one resume with its labelled jobs (No / Potential / Good Fit), and only queries with at least 3 jobs and at least 2 distinct labels are kept. None of the test jobs appear in training, but the resumes do overlap with the train split.
- `random` is the score of a random ordering, i.e. the floor any engine has to beat.
- The older 100-pair "locked" set is still evaluated, but its labels were generated from skill-overlap rules, so it favours skill-based scorers. It's kept for continuity only.
- The job corpus has 50,000 postings but only **337 distinct job texts**. The engines index distinct jobs and report how many postings share each one.

---

## Architecture

```mermaid
flowchart LR
    subgraph Offline
        Jobs[jobs_cleaned.parquet] --> Prep[prepare_corpus: dedupe + canonical skills]
        Prep --> TFIDF[tfidf_ranker.pkl]
        Prep --> FAISS[faiss_index.bin + metadata]
        HF[HF labelled pairs] --> Train[train_ranker: LambdaRank + Platt]
        TFIDF --> Train
        Train --> LGBM[lgbm_ranker.txt + calibration]
    end
    subgraph Serving
        UI[Streamlit UI] -- HTTP --> API[FastAPI]
        API --> Parser[in-memory PDF/DOCX/TXT parser]
        API --> Engines{tfidf / faiss / lgbm}
        Engines --> Explainer[skill-gap explainer]
    end
```

The UI is a thin HTTP client: models are loaded once, in the API.

## Repository layout
```
backend/
  src/
    api/            FastAPI app (create_app) and request/response models
    config.py       All paths and limits; override with MATCHER_* env vars
    engines.py      Loads available engines from artifacts
    matching/       Skill-gap explanations
    nlp/            Skill extractor (taxonomy n-grams) and cached sentence embedder
    parser/         In-memory resume parsing
    ranking/        Corpus prep, TF-IDF, FAISS, features, two-stage LightGBM
  scripts/          build_artifacts, train_ranker, evaluate, data prep
  tests/            pytest suite (unit, API, model)
frontend/app.py     Streamlit client of the API
data/processed/     Job corpus, resumes, skills taxonomy (committed)
models/             LightGBM model + calibration (committed); TF-IDF/FAISS are built
docs/               Benchmarks, audit report, improvement plan
```

---

## Quickstart

### Docker
```bash
docker compose up --build
```
- API: http://localhost:8000/docs
- UI: http://localhost:8501

The API image builds the TF-IDF/FAISS artifacts and bakes in the embedding model at build time, so containers start offline.

### Local
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
python -m backend.scripts.build_artifacts      # ~1 min; downloads MiniLM on first run
uvicorn backend.src.api.main:app --port 8000
streamlit run frontend/app.py                   # in a second terminal
```

### Tests, lint, evaluation
```powershell
pytest -q                     # all tests; -m "not slow" skips the embedding-model tests
ruff check backend frontend
python -m backend.scripts.evaluate
```

### Retraining the re-ranker
```powershell
python backend/scripts/download_materials.py   # fetches the HF labelled pairs into data/raw/
python -m backend.scripts.train_ranker
```

---

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/live`, `/health/ready` | Liveness, and readiness with the list of loaded engines |
| GET | `/engines` | Available engines and the default |
| POST | `/parse` | Upload a PDF/DOCX/TXT (max 2 MB) or send `text` form data. Returns text, skills and experience years |
| POST | `/match` | `{resume_text, job_description, job_title?, model?}`. Returns score, matched/missing skills and an explanation |
| POST | `/rank` | `{resume_text, top_k (1–50), model?, filters?: {location, company, title}}`. Returns ranked jobs |
| POST | `/feedback` | Thumbs up/down on a result (resume IDs are stored hashed) |

`model` is one of `tfidf`, `faiss` or `lgbm`. An engine that isn't loaded returns 422.

### Configuration
All settings live in [`backend/src/config.py`](backend/src/config.py). Override them with environment variables, for example:

- `MATCHER_MODELS_DIR`
- `MATCHER_DEFAULT_ENGINE`
- `MATCHER_CORS_ORIGINS='["https://app.example"]'`
- `MATCHER_MAX_UPLOAD_BYTES`
- `WEB_CONCURRENCY` (number of uvicorn workers)

---

## Privacy, fairness & limitations
- **No resume storage.** Uploads are parsed in memory and never written to disk. Feedback logs contain only a hashed resume ID.
- **Training data is anonymised.** PII (emails, phone numbers, URLs) is scrubbed from the training resumes.
- **Fairness check is limited.** Swapping candidate names doesn't change scores, but the check is narrow: the engines don't see names at all. Proxy attributes (schools, locations, career gaps) haven't been audited yet.
- **Advisory only.** This is a skill-gap and job-discovery tool, not a system for screening or rejecting candidates.
- **Small corpus.** 337 distinct jobs, and the text is synthetic. Treat the rankings as a demo of the method, not as labour-market coverage.
- **Roadmap.** See [`docs/IMPROVEMENT_PLAN.md`](docs/IMPROVEMENT_PLAN.md). Earlier audit claims are corrected in the addendum to [`docs/INDEPENDENT_AUDIT_REPORT.md`](docs/INDEPENDENT_AUDIT_REPORT.md).
