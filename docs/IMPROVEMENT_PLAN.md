# Review & Improvement Plan — Resume-to-Job Matcher

Date: 2026-11-29 · Scope: whole repo at commit `25ccd85`

The plan has two parts. **Part A, "make it better"**, comes first: fix what is broken, make the numbers honest and clean up the code. **Part B, "make it scalable"**, comes after: the architecture changes that let it serve real traffic and a growing job corpus. Part A comes first because several Part B decisions (which model to serve, how to index) depend on having a benchmark you can trust.

---

## 1. Review findings

### 1.1 Critical: the project doesn't run from a fresh clone

| # | Finding | Where |
|---|---------|-------|
| C1 | `models/*.pkl` and `models/*.bin` are gitignored, so `tfidf_ranker.pkl` and `faiss_index.bin` are missing from the repo. The API crashes on startup in `TFIDFJobRanker.load()`. Docker images copy an empty `models/`, so they crash too. The FAISS and LGBM tests skip silently, which is why "8/8 passing" still shows. | `.gitignore`, `backend/src/api/main.py:51` |
| C2 | The frontend container can't start. `frontend/app.py` imports the backend ML modules (sklearn, faiss, sentence-transformers, pdfplumber), but `frontend/requirements.txt` only installs streamlit/requests/pandas. | `frontend/app.py:21-34`, `frontend/requirements.txt` |
| C3 | The frontend never calls the API. `API_URL` is set in compose and ignored, and Streamlit loads every model itself. Running compose therefore loads the models twice (about 2× RAM), and the API isn't really part of the product. | `frontend/app.py:78-90`, `docker-compose.yml` |
| C4 | The root `Dockerfile` is stale: it copies `src/`, which no longer exists after the backend/frontend split. | `Dockerfile` |

### 1.2 Critical: the benchmark and headline claims don't hold up

| # | Finding | Evidence |
|---|---------|----------|
| B1 | **P@5 = 0.8 is guaranteed for any model, including a random one.** Every query in `test_pairs_100.json` has exactly 5 candidates with labels `[0,1,1,2,2]`, so 4 of the 5 are "relevant" whatever the order. | Label distribution of all 20 queries |
| B2 | **The "50,000 job corpus" holds only 337 unique descriptions and 140 unique titles.** Top-10 results are mostly near-duplicates, and the "50k" claims in the README, UI and API overstate the real coverage about 150×. | `jobs_cleaned.parquet`: `description.nunique() == 337` |
| B3 | **The TF-IDF baseline beats both "advanced" models** on NDCG@5 and MRR, yet the README calls LightGBM "Recommended" and makes it the default. The report even prints "+-7.3% vs Baseline". | `docs/benchmark_results.md` |
| B4 | The latency numbers measure `score_pair` on 5 candidates. They don't measure `rank_jobs` over the corpus, which is the operation users actually wait on. | `backend/scripts/evaluate.py:84-90` |
| B5 | 20 queries is too small a sample to tell 0.82 from 0.89 apart. No confidence intervals are reported. | — |
| B6 | The docs describe LambdaRank, but the model is trained with `objective: regression`. | `backend/scripts/train_ranker.py:83` |

### 1.3 ML correctness bugs

| # | Finding | Where |
|---|---------|-------|
| M1 | **Train/serve skew on `title_match`.** Training always passes `job_title="Target Role"`, which makes the feature roughly 0, while serving passes real job titles. The model never learned what this feature means. | `train_ranker.py:69` vs `lgbm_ranker.py:120` |
| M2 | **One model, two score scales.** `score_pair` uses `sigmoid(2x)` and `rank_jobs` uses `(x+1)*50`, so the same resume/job pair can show different scores on the Match tab and the Recommendations tab. | `lgbm_ranker.py:83` vs `:138` |
| M3 | `rank_jobs` calls `tfidf.score_pair` 50 times. Each call re-vectorizes the resume and a full description, so that's 50× redundant work per request. The job TF-IDF matrix is already precomputed. | `lgbm_ranker.py:109-111` |
| M4 | About 13% of job skills aren't canonical taxonomy names, and some are broken fragments (for example `"Social media platforms (e.g."`). Resume skills are always canonical, so those job skills always show up as "missing", which inflates the gap list and lowers the overlap feature. | `jobs_cleaned.parquet` skills column, `backend/scripts/ingest_jobs.py` |
| M5 | Very short aliases (`go`, `cv`, `qa`, `ml`, `dl`, `xv`) match ordinary English words ("go to market", "attached CV"), which produces false positive skills. | `skills_taxonomy.json`, `nlp/skill_extractor.py` |
| M6 | `clean_extracted_text` strips every non-ASCII character. Accented names, non-English resumes and symbols get damaged before skill extraction. | `parser/resume_parser.py:39` |
| M7 | `.doc` (legacy Word) files are sent to `python-docx`, which only reads `.docx`, so they fail. | `parser/resume_parser.py:55` |
| M8 | `filters` exist in the ranker interface but the API never exposes them, TF-IDF ignores them, and FAISS over-fetches only 2× before filtering, so filtered requests return fewer than `top_k` results. | `ranking/*.py`, `api/models.py` |

### 1.4 API & security

| # | Finding | Where |
|---|---------|-------|
| S1 | **Path traversal and filename collisions on upload.** The temp file is written to `data/temp/{file.filename}` with the client-supplied name, so a name like `../../x` escapes the folder, and two users uploading `resume.pdf` at the same time overwrite each other. The Streamlit app has the same bug. | `api/main.py:110`, `frontend/app.py:130` |
| S2 | The 2 MB limit is checked only after the whole upload has been read into memory. There's no limit on pasted `text`/`resume_text` length either. | `api/main.py:101` |
| S3 | `allow_origins=["*"]` combined with `allow_credentials=True` is an invalid and unsafe CORS setup. | `api/main.py:75-81` |
| S4 | There's no auth, rate limiting or request-size middleware. | — |
| S5 | `/health` always returns "healthy" and has no readiness signal. An unknown `model` name silently falls back to lgbm instead of returning 422. | `api/main.py:83-96` |
| S6 | Feedback is appended to a local `data/logs/feedback.jsonl`. It's lost when the container restarts and breaks with more than one replica. | `api/main.py:186-194` |

### 1.5 Code quality & reproducibility

- `sys.path` hacks and duplicated `try: from src… except: from backend.src…` imports in every module. The code needs to be a real package (`pyproject.toml`).
- Artifact paths are found by guessing several cwd-relative locations (`get_default_path` is copy-pasted 4 times). This should be one settings object read from env.
- Dependencies are unpinned (`>=`), so builds aren't reproducible. `spacy` and `mlflow` are installed and the spaCy model is downloaded in Docker, but neither is used anywhere: that's dead weight in the image.
- `print` instead of logging. No request IDs, metrics or tracing.
- Tests pass vacuously when artifacts are missing (`if os.path.exists(...)`). There are no API tests, no CI and no linting or type checking.
- About 17 MB of data, two `.docx` planning files and model files are committed to git. Use DVC, Git LFS or a release-artifact bucket.
- The UI hardcodes "50,000". `README.md` repeats the `data/` tree twice. `PROGRESS.md` links to pre-split paths (`src/…`).

---

## Part A: Make it better (do this first)

### Phase A0: Make it run and make it honest (≈ 2–3 days)
Goal: `git clone && docker compose up` works, and every number in the README is true.

1. **Artifacts:** add `make artifacts` (or `python -m backend.scripts.build_all`) to rebuild TF-IDF/FAISS/LGBM from `data/processed`. Have the backend fail fast with a clear message if artifacts are missing. Publish the built artifacts as a GitHub Release or in a bucket and download them at image-build time. (C1)
2. **Frontend becomes a thin API client:** replace the backend imports in `frontend/app.py` with `requests` calls to `API_URL` (`/parse`, `/match`, `/rank`, `/feedback`). Then the frontend image has no ML dependencies and models load only once. (C2, C3)
3. Delete the stale root `Dockerfile` and the root `requirements.txt`, or point them at the new layout. Remove `version:` from compose. Add healthchecks and `depends_on: condition: service_healthy`. (C4)
4. **Fix the upload handling:** parse from `BytesIO` (pdfplumber and python-docx both accept file objects) and stop writing temp files. If a temp file is unavoidable, use `tempfile.NamedTemporaryFile`. Check `Content-Length` and stream with a size cap. Add `max_length` to text fields. (S1, S2)
5. Fix CORS to an explicit origin list from env. Return 422 for an unknown `model` (use a `Literal["tfidf","faiss","lgbm"]` enum). Split health into `/health/live` and `/health/ready`. (S3, S5)
6. **Correct the README/PROGRESS claims:** drop P@5 (or recompute it on a valid benchmark), report the real unique-job count, make TF-IDF the default until another model beats it, and correct the "LambdaRank" wording. (B1–B3, B6)

### Phase A1: Fix the ML pipeline (≈ 1–2 weeks)
Goal: the "advanced" models really beat the baseline, on a benchmark that can show it.

1. **Data:** deduplicate the job corpus (exact plus near-duplicate via MinHash or embedding clustering). Either source a larger real corpus or present this one honestly as ~337 jobs. Re-run skill extraction on job descriptions with the same `SkillExtractor` used for resumes, so both sides share one vocabulary, and drop the fragment-y source skills. (B2, M4)
2. **A benchmark that can tell models apart:**
   - ≥200 queries, with ≥20–50 candidates each and a varied label mix (not a fixed `[0,1,1,2,2]`).
   - Evaluate **retrieval** too (Recall@50 of stage 1 over the full corpus), not just reranking of a fixed candidate set.
   - Report NDCG@10, MRR and Recall@k with bootstrap confidence intervals. Measure latency of `rank_jobs` end to end.
   - Write results to versioned JSON as well as markdown, and fail CI if NDCG drops by more than X. (B1, B4, B5)
3. **Fix the ranker:**
   - Generate training features with the same code path as serving: one `FeatureBuilder` class used by both `train_ranker.py` and `lgbm_ranker.py`. Pass real titles during training, or drop `title_match`. (M1)
   - Train with `objective: lambdarank` and `group=` per resume query, and do the train/val split grouped by resume, not by row. (B6)
   - Use one calibration function (for example isotonic or Platt fitted on validation) for both `score_pair` and `rank_jobs`. (M2)
   - Compute TF-IDF sims for all candidates in one sparse matrix-vector product against the precomputed `job_matrix`, so there are no per-candidate transforms. (M3)
   - Add stronger features: BM25 score, a cross-encoder score (for example `ms-marco-MiniLM-L-6-v2` on the top 20 only), experience-years gap, seniority match, and location match.
   - Try **hybrid retrieval** (BM25 ∪ dense, merged with reciprocal rank fusion) as stage 1. Given B3, lexical signals clearly matter for this data.
4. **Skill extraction:** require word boundaries and add a context or allowlist for aliases of 2 characters or fewer, plus a stop-alias list (`go`, `cv`, `qa`…). Add a labelled skill-extraction test set (about 100 sentences) with precision/recall targets. (M5)
5. **Parser:** keep Unicode (NFKC-normalise instead of stripping), support `.doc` via `antiword`/`textract` or reject it with a clear error, add OCR fallback detection for scanned PDFs, and split resumes into sections (experience, education, skills) so experience years can be filled in. (M6, M7)
6. Track experiments with MLflow (already listed, just unused) or a simple `runs/` JSON log: data hash, params, metrics, artifact hash.

### Phase A2: Code quality and developer experience (≈ 3–5 days, can run alongside A1)
1. Add `pyproject.toml` with packages `matcher` (core library), `matcher_api` and `matcher_ui`. Remove every `sys.path` hack and dual import.
2. Add `Settings` (pydantic-settings) for all paths, model names, limits and CORS origins, configured through env vars.
3. Pin dependencies with a lock file (`uv` or `pip-tools`). Remove `spacy` and `mlflow` unless they get used.
4. Switch to structured logging (JSON) with request IDs.
5. Tests:
   - Use tiny fixture artifacts (a 200-job corpus built in a session fixture) so model tests **always run**.
   - Add API tests with `TestClient` for every endpoint, plus error paths (oversized file, bad model name, empty input, traversal filename).
   - Add a property test that the score is in [0, 100] and that `score_pair` and `rank_jobs` give the same score for the same pair.
6. CI with GitHub Actions: `ruff`, `mypy`, `pytest`, a Docker build and a small benchmark smoke test.
7. Pre-commit hooks. Move large data out of git (DVC with a remote, or LFS).

**Exit criteria for Part A:** a fresh clone builds and runs. CI is green. The benchmark has CIs and the default model is the best one on it. README numbers are reproducible with one command.

---

## Part B: Make it scalable

Current shape: one process holds TF-IDF, FAISS and the MiniLM encoder in memory and does everything synchronously on each request. That works for a demo. The bottlenecks, in order of when they will hit:

1. **CPU-bound encoding per request** (MiniLM on a whole resume, about 400–600 ms on 1 CPU). This limits throughput to about 2 requests per second per core.
2. **Memory per replica.** Every replica loads the full index, metadata (including full descriptions stored as Python dicts) and the encoder.
3. **Brute-force search.** `IndexFlatIP` is O(N) and fine up to about 1M vectors, but it can't filter and can't be updated without a full rebuild.
4. **State on local disk** (feedback logs and model files), which blocks horizontal scaling.

### Target architecture

```
              ┌────────────┐
  Browser ──▶ │  Frontend  │  (Streamlit now → Next.js/React later; static, CDN)
              └─────┬──────┘
                    │ HTTPS
              ┌─────▼──────┐   rate limit, auth (API key / JWT), request size cap
              │  API GW /  │
              │  FastAPI   │  stateless, N replicas, async
              └─┬───┬───┬──┘
       parse    │   │   │  cache lookups
   ┌────────────▼┐  │  ┌▼───────────┐
   │ Parse worker│  │  │ Redis      │  embeddings by resume hash, rank results, rate limits
   │ (queue)     │  │  └────────────┘
   └─────────────┘  │
          ┌─────────▼─────────┐        ┌──────────────────────┐
          │ Embedding service │        │ Vector + keyword DB  │
          │ ONNX/int8 MiniLM, │──────▶ │ Qdrant / OpenSearch /│  HNSW + metadata filters
          │ batched           │        │ pgvector             │  + BM25 (hybrid)
          └───────────────────┘        └──────────▲───────────┘
                                                  │ incremental upserts
   ┌──────────────┐   ┌──────────────┐   ┌────────┴─────────┐
   │ Postgres     │◀──│ Ingestion    │──▶│ Index builder    │
   │ jobs, users, │   │ pipeline     │   │ (embed new jobs) │
   │ feedback     │   │ (scheduled)  │   └──────────────────┘
   └──────┬───────┘   └──────────────┘
          │ feedback + labels
   ┌──────▼───────┐   ┌───────────────────┐
   │ Training job │──▶│ Model registry    │  versioned artifacts (S3/GCS + MLflow)
   │ (offline)    │   │ API loads by tag  │
   └──────────────┘   └───────────────────┘
```

### Phase B1: Scale one node vertically (≈ 1 week)
Cheap wins that get roughly 5–10× throughput without new infrastructure.

1. **Faster encoder:** export MiniLM to ONNX with int8 quantization (`optimum`) and cap input at 256 tokens explicitly. Expect 3–5× faster CPU inference. Optionally embed resume sections and pool them instead of truncating.
2. **Cache:** key on a hash of the normalized resume text, storing embedding, skills and rank results, with an LRU in-process first and Redis later. The same resume is typically re-submitted many times while users switch engines and tabs.
3. **Vectorize the rerank** (M3) and batch the LightGBM prediction (already batched). Store job metadata as columnar arrays (numpy/pyarrow) rather than 50k Python dicts, and don't keep full descriptions in RAM; fetch them by ID for the top-k only.
4. **Concurrency:** run uvicorn with workers equal to cores, or gunicorn with uvicorn workers. Offload CPU-heavy work so it doesn't block the event loop. Use `preload_app` and memory-map the FAISS index (`faiss.read_index(path, faiss.IO_FLAG_MMAP)`) so workers share pages.
5. **Load test** with Locust or k6 and set SLOs, for example p95 `/rank` < 300 ms at 20 RPS on 2 vCPU, so future changes have a baseline.

### Phase B2: Make it stateless and observable (≈ 1–2 weeks)
1. Store jobs, feedback and (opt-in) users in **Postgres**. Feedback becomes a table with resume hash, job id, model version and timestamp: the label source for future training.
2. Move **model artifacts to object storage** (S3/GCS/R2) with a version tag. The API downloads them or mounts them read-only at startup. This allows rollbacks and canaries.
3. **Observability:** Prometheus metrics (latency per endpoint and stage, cache hit rate, model version), OpenTelemetry traces across parse → embed → retrieve → rerank → explain, and Sentry for errors.
4. **Security:** API keys or JWT, per-key rate limits in Redis, request-size limits at the gateway, and dependency scanning in CI. Keep the "no raw resume retention" promise: log hashes, never text.
5. **Async parsing:** a large PDF or OCR job goes to a worker queue (RQ/Celery/Arq), and the client polls or uses SSE. `/rank` stays synchronous for text input.

### Phase B3: Scale out the corpus and the traffic (≈ 2–4 weeks, when needed)
Triggers: more than ~1M jobs, a need for filters (location, seniority, salary, recency), or jobs arriving continuously.

1. **Replace the flat FAISS index with a vector DB that has HNSW and filtering:** Qdrant or Weaviate (simplest), OpenSearch (gives BM25 plus kNN hybrid in one engine), or pgvector (fewest moving parts if Postgres is already there). Filtered search then returns exactly `top_k` (fixes M8).
2. **Incremental ingestion:** a scheduled pipeline (Prefect/Airflow/cron) that fetches, deduplicates, extracts skills, embeds and upserts. Retire jobs by TTL. No more full-index rebuilds.
3. **A separate embedding service** (Triton or a small FastAPI with dynamic batching) that scales on CPU/GPU independently of the API tier.
4. **Kubernetes or a managed container platform** (Cloud Run, ECS, Fly) with HPA on CPU/latency. The API tier stays stateless, and the vector DB and Postgres are managed.
5. **Learning loop:** feedback → labelled pairs → periodic LambdaRank retraining → offline eval gate (must beat the current model on the benchmark with CIs) → shadow → canary → promote. Add drift monitoring on input skill distributions.
6. **Frontend:** once the product needs accounts, saved resumes or a polished UX, move from Streamlit to Next.js or React behind a CDN. Streamlit stays as an internal demo and debug tool.

### Phase B4: Product and fairness at scale (ongoing)
- Expand the fairness audit beyond name swaps (0.0 drift is expected when the model never sees names after PII scrubbing). Test proxies too: school names, gaps in employment, location and gendered wording. Report the results per category.
- Multilingual support (`paraphrase-multilingual-MiniLM`) once M6 is fixed.
- Explanations grounded in the resume text: show the sentence that evidences each matched skill.

---

## Suggested order and milestones

| Milestone | Contents | Outcome |
|-----------|----------|---------|
| **M1: Runs anywhere** | A0.1–A0.5 | Fresh clone + `docker compose up` works. Uploads are safe. |
| **M2: Honest numbers** | A0.6, A1.1, A1.2 | Deduplicated corpus, a valid benchmark with CIs, true README. |
| **M3: Better model** | A1.3–A1.5 | The reranker beats TF-IDF/BM25 with significance, or the simpler model ships. |
| **M4: Clean codebase** | A2 | Package, settings, pinned deps, always-running tests, CI. |
| **M5: Fast single node** | B1 | ONNX encoder, caching, mmap index, load-tested SLOs. |
| **M6: Production-ready** | B2 | Postgres, artifact store, metrics/tracing, auth and rate limits. |
| **M7: Scale-out** | B3 | Vector DB with filters, incremental ingestion, autoscaling, retraining loop. |

M1 and M2 are the highest-value, lowest-effort steps and should land before anything else. M5 is where the "scalable" work starts paying off. M7 is only worth building once there is real traffic or a corpus far beyond 337 distinct jobs.

---

## Status: 2026-11-29 (v1.1)

**Done**
- **M1: runs anywhere.**
  - Artifacts build with `python -m backend.scripts.build_artifacts`, and the API image builds them itself and bakes in the model.
  - The UI is now an API client with no ML dependencies, which fixes the broken frontend container.
  - The stale root Dockerfile is gone, and compose has healthchecks.
  - Uploads are parsed in memory, with size and type checks.
  - CORS is limited to an origin list, unknown engines return 422, and health is split into `/health/live` and `/health/ready`.
- **M2: honest numbers.**
  - The corpus is deduplicated to 337 distinct jobs, and each result carries a `posting_count`.
  - Job skills are now canonical taxonomy names.
  - The new benchmark uses human labels (222 queries) with bootstrap CIs and a random-ordering floor. P@5 is no longer reported.
  - README, PROGRESS and the audit addendum are corrected.
- **M3, partly.**
  - The ranker is now real LambdaRank with resume query groups and one shared feature function, so there is no train/serve skew.
  - Platt calibration means the same pair gets the same score in `/match` and `/rank`.
  - TF-IDF similarities are computed in one vectorised pass, and stage 1 is hybrid retrieval.
  - Skill-alias false positives are fixed.
  - The parser keeps Unicode, estimates experience years, and rejects `.doc` files with a clear error.
  - **Result:** TF-IDF is still the best engine on held-out jobs (NDCG@5 0.721 vs 0.688 for LightGBM), so it is the default.
- **M4: clean codebase.** `pyproject.toml`, a `Settings` object with `MATCHER_*` env vars, no `sys.path` hacks, pinned dependencies, 57 tests that always run (unit, API and model), ruff, and GitHub Actions CI including Docker builds.
- **M5, partly.** LRU caches for query embeddings and skill extraction, a memory-mapped FAISS index, model warm-up at startup, and `WEB_CONCURRENCY` workers.

**Remaining**
- **M3:**
  - Improve the re-ranker so it beats TF-IDF: add BM25 and cross-encoder features, and get more labelled jobs.
  - Clean the noisy ESCO soft skills out of job skills (e.g. "Perform Cleaning Duties").
  - Repair broken characters in PDFs (e.g. `ftfy`).
  - Add OCR detection for scanned PDFs.
- **M5:** export the encoder to ONNX/int8, add a Redis cache, and set load-test SLOs.
- **M6, M7:** the infrastructure phases (Postgres, artifact store, metrics and auth, vector DB, incremental ingestion). These need hosting decisions first.
- The Docker images haven't been built locally (Docker isn't installed on the dev machine); the new CI job builds and smoke-tests them.

## Status: 2026-12-01 (v1.2)

M3, M5 and M6 are merged.

- **M3, ranker quality:**
  - The re-ranker now uses TF-IDF and `bge-small` similarity, chosen by 5-fold cross-validation grouped by job.
  - It still doesn't beat TF-IDF on the held-out test set (0.696 vs 0.721). With only 71 test jobs, the benchmark can't detect a difference this small; that would need roughly 1,500 labelled jobs.
- **M3, data quality:**
  - A filter drops generic and wrong-meaning skills, raising extraction precision from 0.66 to 0.91 on 52 labelled sentences.
  - Garbled characters in PDFs are repaired (`ftfy`).
  - Scanned PDFs are rejected with a 422 and a clear message.
- **M5:**
  - An ONNX embedding backend (`MATCHER_EMBEDDING_BACKEND=onnx`), with an optional int8 version.
  - Locust load tests, and proposed latency targets in `docs/performance.md`.
- **M6:**
  - Feedback is stored in SQL (SQLite by default, Postgres in compose).
  - Optional Redis for rate limiting and the `/rank` cache.
  - API-key auth and Prometheus `/metrics`.
  - CI runs the tests against Postgres and Redis and brings up the full compose stack.

**Remaining**
- **M7, scale-out:** vector DB, incremental ingestion, autoscaling and a retraining loop. These depend on hosting decisions.
- **Labelled data:** collect more labelled jobs; the ranker can't improve measurably without them.
- **Default embedding backend:** decide whether to switch to ONNX int8 after measuring on dedicated hardware.
