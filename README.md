# Nokri

Resume-to-job matching with skill-gap explanations: a FastAPI service with three ranking engines and a React web app.

Upload a resume and see the jobs you fit best and the skills to learn next. Nokri scores a resume against every job, shows a **fit band** (Strong / Good / Partial / Weak) with a "why this score" breakdown, and turns the missing skills into a learning roadmap.

**What the web app does**
- **Upload or paste a resume**, or try a sample. Everything stays in your browser tab; the server never stores resume text.
- **Editable profile:** fix the detected skills and years of experience, and get a rule-based resume health check.
- **Job explorer:** filters (location, company, role, minimum fit, experience), sorting, shareable URLs, and job details with your skills highlighted in the text.
- **Shortlist and compare:** save jobs with notes, compare up to 3 side by side, and export to CSV or PDF.
- **Insights:** the missing skills that would improve your fit for the most jobs, plus a "what if I learn X?" simulator.
- **Admin dashboard:** feedback, cache hit rate and benchmarks (admin key required).
- Light and dark themes, phone-sized layouts and keyboard support; accessibility checks run in CI.

There are three interchangeable engines:

| Engine | How it works |
|---|---|
| `tfidf` | TF-IDF (1–2 grams) cosine similarity. **Default**: best on the human-labelled benchmark. |
| `faiss` | `all-MiniLM-L6-v2` sentence embeddings + FAISS inner-product search. |
| `lgbm` | Hybrid retrieval (TF-IDF ∪ `bge-small` candidates) followed by a LightGBM LambdaRank re-ranker on TF-IDF and `bge-small-en-v1.5` similarity, chosen by job-grouped cross-validation, with Platt-calibrated scores. |

The system runs on 1 CPU and needs less than 1 GB of RAM.

---

## Benchmarks

Full results, with 95% bootstrap confidence intervals, are in [`docs/benchmark_results.md`](docs/benchmark_results.md). Regenerate them with `python -m backend.scripts.evaluate`.

| Engine | NDCG@5 (human labels) | MRR (Good Fit) | `rank_jobs` p50 / p95 |
|---|---|---|---|
| random ordering (floor) | 0.662 [0.630–0.692] | 0.466 [0.421–0.513] | n/a |
| **tfidf** (default) | 0.721 [0.693–0.750] | 0.540 [0.490–0.588] | 3 / 4 ms |
| faiss | 0.698 [0.666–0.728] | 0.510 [0.463–0.559] | 73 / 92 ms |
| lgbm | 0.696 [0.663–0.729] | 0.478 [0.434–0.522] | 163 / 196 ms |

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
        UI[React web app] -- /api --> API[FastAPI]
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
web/                React + TypeScript + Tailwind app (Vite); typed client generated from web/openapi.json
  e2e/              Playwright end-to-end and accessibility tests
frontend/app.py     Legacy Streamlit client (run.ps1 -Legacy, or compose profile `legacy`)
data/processed/     Job corpus, resumes, skills taxonomy (committed)
models/             LightGBM model + calibration (committed); TF-IDF/FAISS are built
docs/               Benchmarks, performance notes, audit report, roadmap
```

---

## Quickstart

### One command (no Docker)
Needs Python 3.12 and Node.js 20.19+ (without Node the launcher falls back to the legacy Streamlit UI). The first run creates `.venv`, installs CPU-only dependencies, builds the indexes and downloads the two embedding models (about 5 minutes). Later runs start in about 20 seconds.
```powershell
.\run.ps1            # Windows: API + UI, opens http://localhost:8501
```
```bash
./run.sh              # Linux / macOS / Git Bash
```
| Flag (`run.ps1` / `run.sh`) | Effect |
|---|---|
| `-Smoke` / `--smoke` | Set up, start the API, run the end-to-end smoke test on every engine, stop. Non-zero exit on failure |
| `-Setup` / `--setup` | Install and build only |
| `-ApiOnly` / `--api-only` | Start only the API |
| `-NoBrowser` / `--no-browser` | Don't open the browser |
| `-Legacy` / `--legacy` | Serve the old Streamlit UI instead of the web app |
| `-Port` / `--port`, `-UiPort` / `--ui-port` | Change ports (default 8000 / 8501) |

If PowerShell blocks the script, run `powershell -ExecutionPolicy Bypass -File .\run.ps1`. Optional settings go in a `.env` file; copy [`.env.example`](.env.example). On Windows, keep the repo path under ~90 characters or enable long paths, because some torch files exceed `MAX_PATH`.

To try it quickly, paste or upload one of the fictional resumes in [`data/samples/`](data/samples/). Check any running deployment with:
```bash
python -m backend.scripts.smoke_test --base-url http://localhost:8000 --all-engines [--api-key KEY]
```

### Docker
```bash
docker compose up --build
```
- API: http://localhost:8000/docs
- Web app: http://localhost:8501 (nginx serves the app and proxies `/api` to the API, adding the compose API key server-side)
- Legacy Streamlit UI: `docker compose --profile legacy up` → http://localhost:8502

The API image builds the TF-IDF/FAISS artifacts and bakes in the embedding model at build time, so containers start offline.

### Local (manual steps)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
python -m backend.scripts.build_artifacts      # ~1 min; downloads MiniLM on first run (bge-small downloads on first API start)
uvicorn backend.src.api.main:app --port 8000
cd web; npm ci; npm run dev                     # second terminal: http://localhost:5173, proxies /api to :8000
```

### Web app development
```powershell
cd web
npm run dev:mock        # whole UI on mock data, no backend needed
npm test                # unit tests (Vitest + MSW)
npm run e2e             # Playwright flow + accessibility checks, desktop and mobile
npm run lint; npm run typecheck
npm run gen:api         # after changing API models: regenerate types (first: python -m backend.scripts.export_openapi)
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

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | public | Liveness, and readiness with loaded engines and the active `backends` (feedback store, rate limiter, cache, auth) |
| GET | `/metrics` | public | Prometheus metrics (see below) |
| GET | `/engines` | key | Available engines and the default |
| POST | `/parse` | key | Upload a PDF/DOCX/TXT (max 2 MB) or send `text` form data. Returns text, skills and experience years |
| POST | `/match` | key | `{resume_text, job_description, job_title?, model?}`. Returns score, matched/missing skills and an explanation |
| POST | `/rank` | key | `{resume_text, top_k (1–50), model?, filters?: {location, company, title}}`. Returns ranked jobs. Repeats are served from cache (`X-Cache: hit`) |
| POST | `/feedback` | key | Thumbs up/down on a result. Stored in SQL with a hashed resume ID, never resume text. Returns the row `id` |
| GET | `/jobs` | key | Search and filter the distinct jobs (`q`, `location`, `company`, `role`, `page`, `page_size`) with facet counts |
| GET | `/jobs/{id}` | key | One job with its full description and the character spans of each recognised skill |
| POST | `/insights/gaps` | key | Missing skills across your top-N jobs, ranked by how many jobs each would move up a band |
| POST | `/resume/review` | key | Rule-based resume health check (contact, sections, numbers, length, skills, weak openings) |
| GET | `/admin/stats` | admin key | Feedback, cache and traffic stats plus benchmarks. Needs a key from `MATCHER_ADMIN_API_KEYS`; open only when auth is off |

`/match` and `/rank` also accept `skills_override` and `experience_years` (the user's edits; both are part of the cache key), `/rank` filters accept `role` and `min_fit_band`, and every result carries `fit`: band, percentile and the score components.

**Fit bands.** Raw scores aren't comparable across engines, so each score becomes a percentile of that engine's own score distribution (`models/score_calibration.json`, built automatically). The band blends `0.40 × percentile + 0.30 × skill coverage + 0.30 × experience fit` (strong ≥ 0.65, good ≥ 0.55, partial ≥ 0.45). On the held-out human-labelled split the bands are correctly ordered for every engine (`python -m backend.scripts.validate_fit_bands`), but the signal is weak (Spearman 0.11–0.16) and faiss separates good, partial and weak poorly. Because the blend weights similarity and experience, a job can show "Strong fit" with fewer than half its skills matched. The card always shows the matched and missing skill counts next to the band. A stricter skill-coverage rule was tried and rejected, because it broke the band order on the human labels.

`model` is one of `tfidf`, `faiss` or `lgbm`. An engine that isn't loaded returns 422.

**Auth.** When `MATCHER_API_KEYS` is set, every endpoint marked "key" needs an `X-API-Key` header and returns 401 without one. Health and metrics stay public so orchestrators and Prometheus can reach them; keep `/metrics` off the public internet at the proxy. With `MATCHER_API_KEYS` empty (the default) auth is off. The web app sends a key saved in Settings (or a build-time `VITE_API_KEY`); behind the Docker nginx proxy the key is added server-side, so browsers never need it. `docker compose` sets one key, `dev-local-key` unless you override `MATCHER_API_KEY`:
```bash
curl -H "X-API-Key: dev-local-key" -H "content-type: application/json"      -d '{"resume_text":"Python developer","top_k":3}' localhost:8000/rank
```

**Rate limits.** Fixed window per API key (per client IP when auth is off): `MATCHER_RATE_LIMIT_REQUESTS` per `MATCHER_RATE_LIMIT_WINDOW_S`. Responses carry `X-RateLimit-Limit/Remaining/Reset`. Over the limit you get 429 with `Retry-After`. With Redis the count is shared by all replicas. A fixed window costs one atomic `INCR` per request; the price is that a client can burst up to 2x the limit across a window boundary.

**Degradation.** Redis is optional and never fatal. If it is down, the cache acts as a miss and the limiter falls back to per-process counts. A small circuit breaker skips Redis for 5 s after an error, so an outage costs one 0.5 s timeout per 5 s rather than one per request. If the database is unreachable at start-up, the API exits (fail fast, so the orchestrator restarts it). A failed feedback write later returns 503.

**Metrics** (one registry per process; run one worker per container and scale with replicas):

| Metric | Labels |
|---|---|
| `matcher_http_requests_total` | `method`, `route` (template, e.g. `/rank`; unknown paths are `unmatched`), `status` |
| `matcher_http_request_duration_seconds` | `method`, `route` |
| `matcher_engine_duration_seconds` | `engine`, `operation` (`rank_jobs`, `score_pair`) |
| `matcher_rank_cache_requests_total` | `result` (`hit`, `miss`). Hit rate: `rate(...{result="hit"}[5m]) / rate(...[5m])` |
| `matcher_model_loaded` | `engine` (1 loaded, 0 unavailable) |
| `matcher_rate_limited_total`, `matcher_auth_failures_total`, `matcher_feedback_recorded_total` | |

Every response also carries `x-request-id` (your `X-Request-ID` is echoed back if you send one). The same id appears in the JSON access log and in the feedback row.

### Configuration
All settings live in [`backend/src/config.py`](backend/src/config.py). Override them with environment variables, for example:

- `MATCHER_MODELS_DIR`
- `MATCHER_DEFAULT_ENGINE`
- `MATCHER_CORS_ORIGINS='["https://app.example"]'`
- `MATCHER_MAX_UPLOAD_BYTES`
- `WEB_CONCURRENCY` (number of uvicorn workers)

Production infrastructure. Every setting is optional, and with none of them set the API needs no servers:

| Variable | Default | Effect |
|---|---|---|
| `MATCHER_DATABASE_URL` | empty: SQLite at `data/logs/feedback.db` | SQLAlchemy URL for feedback, e.g. `postgresql+psycopg://user:pass@host:5432/matcher`. URL-encode special characters in the password |
| `MATCHER_REDIS_URL` | empty: in-process limiter and cache | e.g. `redis://redis:6379/0`. Shares rate limits and the `/rank` cache across replicas |
| `MATCHER_API_KEYS` | `[]`: auth off | JSON list, e.g. `'["key1","key2"]'`. Several keys allow rotation without downtime |
| `MATCHER_RATE_LIMIT_REQUESTS` | `120` | Requests per window per key. `0` disables limiting |
| `MATCHER_RATE_LIMIT_WINDOW_S` | `60` | Window length in seconds |
| `MATCHER_RANK_CACHE_TTL_S` | `300` | `/rank` cache lifetime. `0` disables it |
| `MATCHER_RANK_CACHE_MAX_ENTRIES` | `1024` | Size bound for the in-process cache (Redis uses TTL plus `maxmemory`) |
| `MATCHER_METRICS_ENABLED` | `true` | Serve `/metrics` |
| `API_KEY` (UI) | empty | Sent by the Streamlit client as `X-API-Key` |

The `/rank` cache key is a SHA-256 over the resume text, the resolved engine, `top_k`, filters, the API version and the index size. Redis never sees resume text, and a redeploy with a new index does not serve stale results.

**Schema.** The `feedback` table (`id, ts, job_id, resume_hash, engine, thumbs_up, notes, model_version, request_id`) is created at start-up with SQLAlchemy `create_all`. That is idempotent and safe on every replica. It is enough for one append-only table, and it adds no migration tool to run. Switch to Alembic when a column first has to change on a database that already holds data, because `create_all` never alters existing tables. Older `data/logs/feedback.jsonl` files are no longer written and are not imported.

---

## Privacy, fairness & limitations
- **No resume storage.** Uploads are parsed in memory and never written to disk. Feedback logs contain only a hashed resume ID.
- **Training data is anonymised.** PII (emails, phone numbers, URLs) is scrubbed from the training resumes.
- **Fairness check is limited.** Swapping candidate names doesn't change scores, but the check is narrow: the engines don't see names at all. Proxy attributes (schools, locations, career gaps) haven't been audited yet.
- **Advisory only.** This is a skill-gap and job-discovery tool, not a system for screening or rejecting candidates.
- **Small corpus.** 337 distinct jobs, and the text is synthetic. Treat the rankings as a demo of the method, not as labour-market coverage.
- **Roadmap.** Open work is listed in [`docs/ROADMAP.md`](docs/ROADMAP.md). Earlier audit claims are corrected in the addendum to [`docs/design_and_privacy_audit.md`](docs/design_and_privacy_audit.md).

---

## License

[MIT](LICENSE)
