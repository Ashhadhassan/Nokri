# Roadmap

What is still open. Shipped work is described in the [README](../README.md); benchmark numbers are in [`benchmark_results.md`](benchmark_results.md) and latency work in [`performance.md`](performance.md).

## Ranking quality
- **More labelled jobs.** The LightGBM re-ranker still does not beat TF-IDF on the held-out human-labelled split (NDCG@5 0.696 vs 0.721). With only 71 test jobs the benchmark cannot detect a difference that small; it would need roughly 1,500 labelled jobs. The re-ranker can't improve measurably until more labels exist.
- **Stronger re-ranker features** once there is data to validate them: BM25 and a cross-encoder score on the top candidates.
- **Fit bands.** Bands are correctly ordered on the human labels but the signal is weak (Spearman 0.11–0.16), and faiss separates good, partial and weak poorly.

## Data
- **Real job ingestion.** The corpus is 337 distinct synthetic jobs. Next step: an adapter interface and a CSV/JSON importer with dedupe and incremental index rebuilds. This depends on choosing licensed data sources.
- **Cleaner skill vocabulary.** Verbose ESCO labels (e.g. "Apply Information Security Policies") still show up in missing-skill lists. Extend `data/processed/skill_filters.json` and down-rank long ESCO phrases.

## Fairness
- The current check only swaps candidate names, and the engines never see names after PII scrubbing, so zero drift is expected. Audit proxy attributes next (school names, employment gaps, location, gendered wording) and report results per category. See [`design_and_privacy_audit.md`](design_and_privacy_audit.md).

## Serving and scale
- **Embedding backend.** Decide whether ONNX int8 becomes the default after measuring on dedicated hardware (see [`performance.md`](performance.md)).
- **Scale-out**, when traffic or corpus size calls for it: a vector database with HNSW and metadata filters (so filtered search always returns `top_k`), incremental ingestion, autoscaling, and a retraining loop (feedback to labels, offline eval gate, shadow, canary). These depend on hosting decisions.
- **Migrations.** The feedback table is created with `create_all`. Switch to Alembic when a column first has to change on a database that already holds data.

## Product
- **Optional tailoring tips** for a chosen job (suggested keywords and bullet rewrites). Off by default, opt-in only, with a clear warning in the UI that resume text would be sent to a third-party service and no logging of that text.
