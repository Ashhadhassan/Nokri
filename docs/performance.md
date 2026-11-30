# Performance: embedding backends, load tests and SLOs

All numbers here come from one Windows laptop (Intel i5-10300H, 4 cores / 8 threads, 8 GB RAM).
Other jobs were running on that laptop during most of the runs. The comparison between backends is the
result. The absolute latencies are only a guide: measure again on the target host before you commit to
the SLOs (see [Reproducing](#reproducing)).

## TL;DR

| | torch (current default) | ONNX int8 |
|---|---|---|
| Embedding agreement with torch (200 resumes) | 1.0 | mean cos 0.991, min 0.983 |
| Ranking quality, HF test NDCG@10 (faiss / lgbm) | 0.758 / 0.749 | 0.760 / 0.752, inside the 95% CI |
| Encode one resume, 1 thread | 97 ms | 81 ms |
| `rank_jobs` p50, 1 thread (faiss / lgbm) | 93 / 101 ms | 81 / 89 ms |
| Encode one resume, 8 threads | 46 ms | 37 ms |
| Private memory after load, 1 thread | 552 MB | 232 MB |
| Server memory, 1 worker / 2 workers (load test) | 0.66-0.89 GB / 1.33-1.47 GB | 0.31-0.54 GB / 0.63-0.67 GB |
| Engine load time | 15-21 s | 3-5 s |
| Load test, 2 vCPU, 2 workers, 2 users: `/rank` p95 and RPS | 232 ms at 11.5 RPS | 157 ms at 16.9 RPS |
| Torch and transformers needed at serving time | yes (~0.7 GB installed) | no |

ONNX fp32 is numerically identical to torch: cos 1.0000 and the same top-10 for every resume. It also uses
half the memory, but it is no faster than torch on this CPU.

**Recommendation: run the API on ONNX int8**, that is `MATCHER_EMBEDDING_BACKEND=onnx` and
`MATCHER_EMBEDDING_ONNX_QUANTIZED=true`, for the small-CPU deployment.
* Memory is the limiting resource in 1-2 GB containers. ONNX int8 halves it: two ONNX workers fit in the
  memory of one torch worker.
* Engines load 4-5× faster, so cold starts are shorter.
* Each request is 15-20% faster.
* Ranking quality is unchanged within its confidence intervals.

The default in code stays `torch` on this branch, for two reasons:
1. These measurements come from a shared laptop, not from the 1-vCPU target.
2. The LightGBM re-ranker was trained on torch embeddings. With int8 its NDCG is unchanged, but only 86% of
   its top-10 jobs stay the same. The ranker track should retrain on the backend that will serve, or at
   least check it, as part of the switch.

Switching is a single environment variable, and the Docker image now includes the ONNX export.

## What changed

* **Embedder** (`backend/src/nlp/embedder.py`). `Embedder` now has two backends behind the same public
  interface: `encode`, `encode_query`, `encode_many_cached`, `dimension` and the LRU query cache.
  * `torch` is sentence-transformers, unchanged.
  * `onnx` needs only `onnxruntime` and `tokenizers`. Mean pooling and L2 normalisation are built into the
    graph.
  * The fp32 graph groups texts of similar length into batches, so short texts are not padded to the
    longest one.
  * The int8 graph encodes one text at a time. Dynamic quantisation uses one activation scale per batch,
    so in a batch a text's vector would depend on the other texts in it (up to 0.03 per dimension). One
    text per call keeps embeddings deterministic. On 1-2 threads it is no slower, because a 256-token input
    costs far more than the per-call overhead that batching saves.
  * The onnxruntime CPU memory arena is turned off. With it on, a single 64-resume batch raised private
    memory from 0.47 GB to 1.74 GB, and the memory was never released. With it off, memory goes back to
    the baseline, at a cost of about 10% single-text latency.
* **Settings**, appended to `Settings`:

  | env var | default | meaning |
  |---|---|---|
  | `MATCHER_EMBEDDING_BACKEND` | `torch` | `torch` or `onnx` |
  | `MATCHER_EMBEDDING_ONNX_QUANTIZED` | `false` | use `model.int8.onnx` instead of `model.onnx` |
  | `MATCHER_EMBEDDING_ONNX_DIR` | `<models_dir>/onnx` | where the export lives |
  | `MATCHER_EMBEDDING_NUM_THREADS` | `0` | intra-op threads for either backend; 0 = runtime default (all cores) |

* **Export script** (`backend/scripts/export_onnx.py`). It needs torch, onnx and sentence-transformers.
  * It loads the model with eager attention, so onnxruntime's BERT optimizer can fuse it into its
    `Attention`, `SkipLayerNormalization`, `BiasGelu` and `EmbedLayerNormalization` kernels. All 6
    attention blocks fuse. The default SDPA export cannot be fused, and its quantised graph was much slower.
  * `model.int8.onnx` uses dynamic int8 with **per-channel** scales on the MatMul and Attention weights.
    Per-tensor scales dropped the mean cosine to 0.94; per-channel keeps it at 0.99.
  * `--check` prints the cosine agreement with torch.
  * The output goes to `models/onnx/`, which is gitignored.
* **Dockerfile** (`backend/Dockerfile`). It runs the export at build time and removes `onnx` again in the
  same layer. The two model files add about 150 MB. Torch stays in the image for now.
* **Load-test tools** (`loadtest/`):
  * `locustfile.py`: the load test.
  * `run_matrix.py`: runs the CPU × workers × backend × users matrix.
  * `bench_embedder.py`: in-process latency, memory and agreement.
  * `quality_by_backend.py`: NDCG and MRR per backend, without touching `docs/benchmark_results.*`.
  * `check_no_torch.py`: serves every engine with torch blocked from importing.
  * `report.py`: prints the tables in this file.

## Embedding agreement and ranking quality

Agreement was measured on 200 real resumes from `resumes_clean.parquet`, truncated to 256 tokens as in
serving. "Overlap@10" is the share of top-10 jobs that the backend and torch have in common. The FAISS
index was built with torch, which is the realistic case when only the query backend changes.

| backend | mean cos vs torch | min cos | overlap@10 faiss | overlap@10 lgbm |
|---|---|---|---|---|
| torch | 1.0000 | 1.0000 | 1.000 | 1.000 |
| onnx-fp32 | 1.0000 | 1.0000 | 1.000 | 1.000 |
| onnx-int8 | 0.9908 | 0.9831 | 0.954 | 0.857 |

The int8 differences only swap near-ties. The ranking-quality benchmark (`python -m
loadtest.quality_by_backend`, which uses the same harness as `docs/benchmark_results.md`) stays inside its
95% CIs:

| benchmark | engine | backend | NDCG@10 [95% CI] | MRR [95% CI] |
|---|---|---|---|---|
| hf_test | faiss | torch | 0.758 [0.733, 0.781] | 0.510 [0.463, 0.559] |
| hf_test | faiss | onnx-int8 | 0.760 [0.736, 0.782] | 0.509 [0.462, 0.556] |
| hf_test | lgbm | torch | 0.749 [0.724, 0.775] | 0.480 [0.431, 0.525] |
| hf_test | lgbm | onnx-int8 | 0.752 [0.728, 0.777] | 0.486 [0.438, 0.531] |
| legacy_locked_100 | faiss | torch | 0.778 [0.733, 0.828] | 0.508 [0.404, 0.621] |
| legacy_locked_100 | faiss | onnx-int8 | 0.791 [0.749, 0.837] | 0.517 [0.412, 0.629] |
| legacy_locked_100 | lgbm | torch | 0.838 [0.800, 0.878] | 0.629 [0.512, 0.750] |
| legacy_locked_100 | lgbm | onnx-int8 | 0.841 [0.806, 0.877] | 0.637 [0.521, 0.754] |

## Latency and memory (in process)

These numbers come from `python -m loadtest.bench_embedder`. Each backend runs in its own process so the
memory figures do not mix.
* "Private MB" is committed private memory. Working-set RSS is not used because Windows trims it under
  memory pressure.
* `rank_jobs` timings use resumes the engine has not seen before, so the query cache is cold.
* The 1-thread run is the closest stand-in for a 1-vCPU container.

**1 thread**

| backend | load (s) | private MB after load | after 200-text batch | encode 1 resume p50 / p95 (ms) | encode 64 (ms) | faiss rank p50 / p95 | lgbm rank p50 / p95 | tfidf rank p50 |
|---|---|---|---|---|---|---|---|---|
| torch | 20.6 | 552 | 701 | 97 / 115 | 6192 | 93 / 106 | 101 / 111 | 2.8 |
| onnx-fp32 | 11.3 | 261 | 417 | 146 / 203 | 8439 | 139 / 237 | 124 / 230 | 3.1 |
| onnx-int8 | 5.3 | 232 | 385 | 81 / 107 | 5253 | 81 / 129 | 89 / 110 | 2.5 |

**All cores (8 threads)**

| backend | load (s) | private MB after load | after 200-text batch | encode 1 resume p50 / p95 (ms) | encode 64 (ms) | faiss rank p50 / p95 | lgbm rank p50 / p95 | tfidf rank p50 |
|---|---|---|---|---|---|---|---|---|
| torch | 14.8 | 1905 | 2131 | 46 / 75 | 4140 | 56 / 82 | 86 / 108 | 3.4 |
| onnx-fp32 | 3.9 | 1614 | 1807 | 46 / 59 | 3392 | 45 / 61 | 76 / 93 | 3.2 |
| onnx-int8 | 3.2 | 1584 | 1774 | 37 / 49 | 2688 | 39 / 48 | 65 / 81 | 3.5 |

Notes:
* With all 8 threads, every backend reserves about 1.3 GB more private memory per process, from the
  per-thread arenas of OpenMP, faiss and LightGBM. Set `MATCHER_EMBEDDING_NUM_THREADS` and
  `OMP_NUM_THREADS` to the container's CPU count.
* The fp32 row on 1 thread is noisier than the others: a re-run measured 108 ms per encode instead of 146.
* Resumes average about 5,900 characters, so they almost always hit the 256-token limit. Encode time per
  resume is therefore close to constant.
  * `MATCHER_EMBEDDING_MAX_TOKENS=128` would roughly halve it, but it changes the embeddings, so it is a
    ranking-quality decision. It is not made here.
* This CPU (Comet Lake) has no AVX-512 VNNI, so int8 gains less here than it would on newer server CPUs.

## Load tests

**The load test** (`loadtest/locustfile.py`) imitates the Streamlit client:
* Each user takes a real resume (one of the first 1,000 non-empty ones) and sends `POST /rank` for the
  top 10.
* One task in four sends `POST /match` against a real job posting instead.
* Requests are split evenly between the `lgbm` and `faiss` engines.
* Users reuse their previous resume 30% of the time, which is answered from the query-embedding cache.
  Every other resume gets a unique suffix, placed past the 256-token limit, so it always misses the cache.
  Without the suffix, later runs against the same server mostly hit the cache, because 1,000 resumes is
  small next to the 512-entry cache. The first version of the matrix had this flaw and was discarded.
* It is a closed loop with no think time, so "users" equals concurrent in-flight requests.

**The matrix runner** (`loadtest/run_matrix.py`):
* Starts uvicorn with `WEB_CONCURRENCY` workers.
* Pins the server's process tree to N logical CPUs, choosing the top ones and avoiding CPU 0. Locust is
  pinned to the remaining CPUs.
* Gives the embedder `MATCHER_EMBEDDING_NUM_THREADS = N / workers`.
* Warms each server up, then measures each user count for 30 s.
* Computes percentiles from a per-request log written by the locustfile. Locust's own summary CSV
  disagreed with its history file, so it is not used.
* Records the host-wide CPU load during each run.
* Sets `MATCHER_RATE_LIMIT_REQUESTS=0` and `MATCHER_RANK_CACHE_TTL_S=0`, so it still measures the engines
  after the prod-infra rate limit and `/rank` cache are merged.

How to read the tables:
* `/rank` columns pool the faiss and lgbm engines, weighted by request count; their latencies are within
  about 10% of each other.
* "server MB" is the private memory of the whole server process tree after the run.
* "host CPU" is the load on the whole machine. Anything well above the server and locust share
  (12-25%) came from other jobs.

**1 vCPU**

| workers | backend | users | total RPS | /rank RPS | /rank p50 / p95 (ms) | /match p50 / p95 (ms) | errors | server MB | host CPU |
|---|---|---|---|---|---|---|---|---|---|
| 1 | onnx-int8 | 1 | 7.3 | 5.3 | 207 / 274 | 49 / 68 | 0 | 310 | 97% |
| 1 | onnx-int8 | 2 | 7.4 | 5.6 | 386 / 568 | 82 / 142 | 0 | 313 | 95% |
| 1 | onnx-int8 | 4 | 10.1 | 7.3 | 517 / 891 | 176 / 452 | 0 | 315 | 100% |
| 1 | onnx-int8 | 8 | 9.8 | 7.6 | 1138 / 1774 | 251 / 800 | 0 | 321 | 100% |
| 1 | torch | 1 | 6.4 | 4.7 | 221 / 307 | 86 / 110 | 0 | 664 | 100% |
| 1 | torch | 2 | 5.3 | 4.1 | 494 / 845 | 164 / 249 | 0 | 685 | 100% |
| 1 | torch | 4 | 7.2 | 5.0 | 828 / 1073 | 335 / 539 | 0 | 730 | 97% |
| 1 | torch | 8 | 7.2 | 5.6 | 1566 / 2594 | 674 / 1094 | 0 | 804 | 97% |
| 2 | onnx-int8 | 1 | 8.0 | 6.0 | 194 / 240 | 43 / 57 | 0 | 634 | 93% |
| 2 | onnx-int8 | 2 | 10.3 | 7.8 | 271 / 441 | 73 / 112 | 0 | 637 | 78% |
| 2 | onnx-int8 | 4 | 13.5 | 10.5 | 389 / 639 | 105 / 168 | 0 | 642 | 39% |
| 2 | onnx-int8 | 8 | 8.8 | 6.9 | 1049 / 2568 | 291 / 868 | 0 | 650 | 70% |
| 2 | torch | 1 | 5.1 | 3.7 | 269 / 352 | 97 / 129 | 0 | 1333 | 97% |
| 2 | torch | 2 | 4.6 | 3.5 | 558 / 1273 | 202 / 250 | 0 | 1356 | 98% |
| 2 | torch | 4 | 4.8 | 3.6 | 1203 / 2238 | 345 / 584 | 0 | 1387 | 99% |
| 2 | torch | 8 | 5.4 | 4.1 | 1873 / 3524 | 877 / 1893 | 4 | 834 | 98% |

**2 vCPU**

| workers | backend | users | total RPS | /rank RPS | /rank p50 / p95 (ms) | /match p50 / p95 (ms) | errors | server MB | host CPU |
|---|---|---|---|---|---|---|---|---|---|
| 1 | onnx-int8 | 1 | 12.5 | 9.7 | 99 / 174 | 25 / 72 | 0 | 519 | 40% |
| 1 | onnx-int8 | 2 | 15.7 | 11.9 | 152 / 290 | 42 / 118 | 0 | 522 | 39% |
| 1 | onnx-int8 | 4 | 17.3 | 13.2 | 297 / 490 | 68 / 156 | 0 | 530 | 40% |
| 1 | onnx-int8 | 8 | 14.5 | 10.7 | 685 / 1217 | 194 / 492 | 0 | 537 | 66% |
| 1 | torch | 1 | 11.7 | 8.5 | 125 / 168 | 44 / 64 | 0 | 889 | 50% |
| 1 | torch | 2 | 12.4 | 9.2 | 222 / 367 | 82 / 173 | 0 | 922 | 51% |
| 1 | torch | 4 | 13.3 | 9.4 | 421 / 609 | 192 / 492 | 0 | 970 | 47% |
| 1 | torch | 8 | 11.8 | 8.5 | 988 / 1325 | 523 / 805 | 0 | 1066 | 50% |
| 2 | onnx-int8 | 1 | 17.2 | 13.3 | 89 / 107 | 20 / 26 | 0 | 648 | 26% |
| 2 | onnx-int8 | 2 | 24.3 | 16.9 | 144 / 157 | 32 / 42 | 0 | 652 | 35% |
| 2 | onnx-int8 | 4 | 17.6 | 13.7 | 304 / 608 | 73 / 133 | 0 | 661 | 59% |
| 2 | onnx-int8 | 8 | 22.2 | 17.1 | 492 / 824 | 133 / 289 | 0 | 667 | 39% |
| 2 | torch | 1 | 12.8 | 9.9 | 109 / 141 | 37 / 61 | 0 | 1324 | 34% |
| 2 | torch | 2 | 15.7 | 11.5 | 188 / 232 | 62 / 86 | 0 | 1337 | 43% |
| 2 | torch | 4 | 16.6 | 11.9 | 355 / 538 | 126 / 208 | 0 | 1381 | 50% |
| 2 | torch | 8 | 15.1 | 11.2 | 729 / 1182 | 244 / 474 | 0 | 1466 | 55% |

The 4 errors in the 1-vCPU, 2-worker torch run at 8 users were requests still in flight when locust shut
down (5.6-6.8 s, all ending at the same instant). They are not server errors. The 834 MB in the same row
looks like a low reading: that configuration measured 1.33-1.39 GB in its other three runs.

What the matrix shows:
* **1 vCPU, 1 worker:** ONNX int8 handled 10-40% more requests per second than torch at each user count,
  with lower `/rank` p95 and half the memory.
* **1 vCPU, 2 workers:** this doubles memory, and torch then needs about 1.35 GB, which does not fit a
  1 GB container. Torch gained no throughput and its tail got worse.
  * ONNX looked better with 2 workers, but those runs had a quieter host (39-77% CPU against about 97% for
    the 1-worker runs). Treat that ONNX result as unproven.
  * Recommendation: one worker per vCPU.
* **2 vCPU, 2 workers** beat 1 worker with 2 threads for both backends: more RPS and a lower p95.
  * ONNX int8 with 2 workers was the best configuration measured: 17-24 RPS in total, `/rank` p95 under
    160 ms up to 2 users, and 0.65 GB in total.
  * Torch needs 1.3-1.5 GB for the same setup.
* Once the CPU is saturated, latency grows roughly linearly with concurrency. No request failed, so the
  server queues work instead of returning errors. That is why each SLO below comes with a load ceiling,
  which autoscaling or the rate limiter has to enforce.
* The 1-vCPU runs shared the machine with other jobs (about 97% host CPU), so their absolute latencies are
  pessimistic. Repeated runs vary by about ±30%. ONNX int8 came out ahead of torch in every repeat at the
  same user count.

## Proposed SLOs

These assume one replica with ONNX int8, `WEB_CONCURRENCY` equal to its vCPU count, and the defaults
top_k = 10 and a cold query cache. "RPS" means `/rank` and `/match` together, in the 3:1 mix above.

| SLO | 1 vCPU / 1 GB | 2 vCPU / 2 GB |
|---|---|---|
| `/rank` p95 (faiss, lgbm) | < 300 ms at ≤ 4 RPS | < 250 ms at ≤ 12 RPS |
| `/rank` p99 | < 600 ms at ≤ 4 RPS | < 500 ms at ≤ 12 RPS |
| `/match` p95 | < 150 ms at ≤ 4 RPS | < 100 ms at ≤ 12 RPS |
| `/rank` with tfidf p95 | < 50 ms | < 50 ms |
| Availability | 99.9% non-5xx per 30 days | same |
| Cold start (container start to `/health/ready` ok) | < 30 s | < 30 s |
| Private memory per worker | < 400 MB | < 400 MB |

How the ceilings were set: at one user (closed loop), 1 vCPU sustained about 5-7 RPS with `/rank` p95
around 270 ms, even on the loaded laptop. 2 vCPU with 2 workers sustained 17-24 RPS with p95 of
107-157 ms. Each ceiling is about 60-70% of those rates, which leaves room for queueing bursts.

With torch, plan for about 25% fewer RPS per vCPU and 0.7 GB per worker; the latency targets can stay the
same. Scale out when sustained load passes the ceiling or `/rank` p95 passes 80% of its target.

Before committing to these numbers, run the matrix once on the target: Linux with a real cgroup CPU quota
(see Reproducing).

## Dropping torch from the API image

`python -m loadtest.check_no_torch` stops `torch`, `transformers` and `sentence_transformers` from being
imported, then loads every engine with the ONNX backend and ranks a resume. It passes, so serving needs
only `onnxruntime`, `tokenizers`, `numpy`, `faiss-cpu`, `lightgbm` and the existing non-ML dependencies.

A torch-free image is a two-stage build:

```dockerfile
# Stage 1: everything that needs torch (export + FAISS index), same as today's image.
FROM python:3.12-slim AS build
# ... install torch (CPU) + backend/requirements.txt + onnx ...
RUN python -m backend.scripts.build_artifacts && python -m backend.scripts.export_onnx

# Stage 2: runtime without torch / transformers / sentence-transformers.
FROM python:3.12-slim
COPY backend/requirements-serve.txt .   # requirements.txt minus sentence-transformers, transformers, huggingface_hub
RUN pip install -r requirements-serve.txt
COPY --from=build /app/models /app/models
COPY --from=build /app/data/processed /app/data/processed
ENV MATCHER_EMBEDDING_BACKEND=onnx MATCHER_EMBEDDING_ONNX_QUANTIZED=true
```

Size change:
* Removed: the CPU torch wheel (553 MB installed here; the Linux CPU wheel and its dependencies are
  similar or larger), transformers (125 MB) and sentence-transformers.
* Added: onnxruntime (54 MB) and the 59 MB int8 model.

Two catches:
1. Without torch, `build_artifacts` cannot run in the runtime stage, so the FAISS index has to come from
   the build stage. The index can be built with either backend; the agreement table above shows that a
   torch-built index works with ONNX query embeddings.
2. If someone sets `MATCHER_EMBEDDING_BACKEND=torch` on that image, the import fails, faiss and lgbm become
   unavailable, and TF-IDF keeps working.

The split requirements file and the image change belong to the infra track, so this branch does not make
them.

## Reproducing

```bash
python -m backend.scripts.build_artifacts
python -m backend.scripts.export_onnx --check          # writes models/onnx/, prints cosine agreement
python -m loadtest.check_no_torch                       # ONNX serving path without torch
python -m loadtest.bench_embedder --threads 1 --out loadtest/results/bench_threads1.json
python -m loadtest.quality_by_backend --out loadtest/results/quality_by_backend.json   # needs data/raw/hf_fit_test.csv
python -m loadtest.run_matrix --cpus 1,2 --workers 1,2 --backends torch,onnx-int8 --users 1,2,4,8 --duration 30
python -m loadtest.report                               # Markdown tables for this file
# ad hoc, with the web UI:
locust -f loadtest/locustfile.py --host http://localhost:8000
```

On Windows with `core.autocrlf=true`, git checks out `models/lgbm_ranker.txt` with CRLF line endings, and
LightGBM then refuses to load it ("Model format error"). Convert the file back to LF before benchmarking.
A `.gitattributes` rule (`models/*.txt -text`) would stop this happening.
