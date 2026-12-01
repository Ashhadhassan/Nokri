"""
Benchmark evaluation for every available engine.

1. Human-labelled re-ranking benchmark: data/raw/hf_fit_test.csv, grouped by
   resume. Only resumes with at least 3 candidate jobs and at least 2 distinct
   labels are kept, so ranking quality can actually differ between models.
   Test jobs never appear in training. Metrics come with 95% bootstrap CIs.
2. Legacy locked set: data/evaluation/test_pairs_100.json. Its labels were
   generated from skill-overlap heuristics, which favours skill-based scoring,
   so it is reported for continuity only. P@5 is not reported: every query has
   4 of 5 relevant candidates, so P@5 is 0.8 for any ordering.
3. Latency of rank_jobs (full retrieval + re-ranking) over the indexed corpus.

Engine comparisons use a paired bootstrap over queries (each engine minus
TF-IDF on the same resumes), which is much tighter than comparing two
independent CIs. Queries share jobs (222 test resumes, 71 jobs), so a second,
job-clustered bootstrap resamples jobs instead; it is the honest one for
asking whether a difference would hold on other jobs. The re-ranker's own model selection (job-grouped CV on the
train split) is copied into the report from models/lgbm_calibration.json.

Usage:  python -m backend.scripts.evaluate [--max-queries N]
"""

import argparse
import json
import time
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from backend.src.config import PROJECT_ROOT, get_settings

LABEL_MAP = {"No Fit": 0, "Potential Fit": 1, "Good Fit": 2}


# ----------------------------------------------------------------- metrics
def dcg_at_k(rels, k: int) -> float:
    r = np.asarray(rels, dtype=float)[:k]
    return float(np.sum((2 ** r - 1) / np.log2(np.arange(2, r.size + 2)))) if r.size else 0.0


def ndcg_at_k(rels, k: int = 10) -> float:
    ideal = dcg_at_k(sorted(rels, reverse=True), k)
    return dcg_at_k(rels, k) / ideal if ideal > 0 else 0.0


def mrr(rels, threshold: int = 2) -> float:
    for i, v in enumerate(rels, start=1):
        if v >= threshold:
            return 1.0 / i
    return 0.0


def ranked_labels(scores, labels) -> List[int]:
    order = np.argsort(-np.asarray(scores, dtype=float), kind="stable")
    return [int(labels[i]) for i in order]


def paired_diff_ci(a, b, n: int = 2000, seed: int = 0):
    """Mean and 95% bootstrap CI of per-query differences a - b."""
    return bootstrap_ci(np.asarray(a, dtype=float) - np.asarray(b, dtype=float), n, seed)


def job_clustered_diff_ci(queries, scores_a, scores_b, k: int = 5, n: int = 500, seed: int = 0):
    """95% CI of mean NDCG@k(a) - NDCG@k(b) when *jobs* are resampled with replacement.

    Each bootstrap draw gives every job a multiplicity; each query keeps its
    pairs repeated by that multiplicity and is scored if it still has >= 3 pairs
    and >= 2 distinct labels (the benchmark's query filter).
    """
    jobs = sorted({j for q in queries for j in q["jobs"]})
    jid = {j: i for i, j in enumerate(jobs)}
    rng = np.random.default_rng(seed)
    est = []
    for _ in range(n):
        mult = rng.multinomial(len(jobs), np.full(len(jobs), 1 / len(jobs)))
        diffs = []
        for q, sa, sb in zip(queries, scores_a, scores_b):
            reps = np.array([mult[jid[j]] for j in q["jobs"]])
            if reps.sum() < 3:
                continue
            labels = np.repeat(q["labels"], reps)
            if len(set(labels.tolist())) < 2:
                continue
            diffs.append(ndcg_at_k(ranked_labels(np.repeat(sa, reps), labels), k)
                         - ndcg_at_k(ranked_labels(np.repeat(sb, reps), labels), k))
        if diffs:
            est.append(np.mean(diffs))
    return float(np.percentile(est, 2.5)), float(np.percentile(est, 97.5))


def bootstrap_ci(values, n: int = 2000, seed: int = 0):
    v = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = rng.choice(v, size=(n, len(v)), replace=True).mean(axis=1)
    return float(v.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


# ------------------------------------------------------------- benchmarks
def load_hf_queries(path: Path, max_queries: int = 0) -> List[Dict]:
    df = pd.read_csv(path)
    df["rel"] = df["label"].map(LABEL_MAP)
    queries = []
    for resume, g in df.dropna(subset=["rel"]).groupby("resume_text", sort=False):
        if len(g) >= 3 and g["rel"].nunique() >= 2:
            queries.append({"resume_text": resume, "jobs": g["job_description_text"].tolist(),
                            "labels": g["rel"].astype(int).tolist()})
    return queries[:max_queries] if max_queries else queries


def load_legacy_queries(path: Path) -> List[Dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [{"resume_text": q["resume_text"],
             "jobs": [f"{c['title']} {c['description']}" for c in q["candidates"]],
             "labels": [c["relevance"] for c in q["candidates"]]} for q in data]


def score_queries(engine, queries, rng=None) -> Dict[str, list]:
    out = {"ndcg@5": [], "ndcg@10": [], "mrr": [], "ms": [], "scores": []}
    for q in queries:
        t0 = time.perf_counter()
        if engine is None:  # random baseline
            scores = rng.random(len(q["jobs"]))
        else:
            scores = engine.score_pairs(q["resume_text"], q["jobs"])
        out["ms"].append((time.perf_counter() - t0) * 1000)
        out["scores"].append(np.asarray(scores, dtype=float))
        r = ranked_labels(scores, q["labels"])
        out["ndcg@5"].append(ndcg_at_k(r, 5))
        out["ndcg@10"].append(ndcg_at_k(r, 10))
        out["mrr"].append(mrr(r, 2))
    return out


def _query_caches(engine):
    caches = []
    if hasattr(engine, "embedder"):
        caches.append(engine.embedder._cache)
    if hasattr(engine, "retriever"):
        caches.append(engine.retriever.embedder._cache)
    if getattr(engine, "job_vectors", None) is not None:
        caches.append(engine.job_vectors.encoder._cache)
    return caches


def rank_latency(engine, resumes: List[str], top_k: int = 10) -> Dict[str, float]:
    engine.rank_jobs(resumes[0], top_k=top_k)  # warm-up
    times = []
    for text in resumes:
        for c in _query_caches(engine):
            c.clear()
        t0 = time.perf_counter()
        engine.rank_jobs(text, top_k=top_k)
        times.append((time.perf_counter() - t0) * 1000)
    return {"p50_ms": float(np.percentile(times, 50)), "p95_ms": float(np.percentile(times, 95))}


def fmt(m, lo, hi):
    return f"{m:.3f} [{lo:.3f}, {hi:.3f}]"


def main(max_queries: int = 0, latency_samples: int = 30):
    from backend.src.engines import load_engines

    s = get_settings()
    reg = load_engines()
    from backend.src.nlp.embedder import get_embedder

    get_embedder().cache_size = 20000
    from backend.src.ranking.rerank_encoder import get_rerank_encoder

    get_rerank_encoder().cache_size = 20000
    names = list(reg.engines)
    print(f"Engines: {names}  (unavailable: {reg.errors or 'none'})")

    results = {"engines": names, "corpus_distinct_jobs": reg.total_indexed, "benchmarks": {}}
    rng = np.random.default_rng(7)
    benches = {}
    hf_path = s.data_dir / "raw" / "hf_fit_test.csv"
    if hf_path.exists():
        benches["hf_test"] = load_hf_queries(hf_path, max_queries)
    else:
        print(f"Skipping human-labelled benchmark: {hf_path} missing (run backend/scripts/download_materials.py)")
    benches["legacy_locked_100"] = load_legacy_queries(s.data_dir / "evaluation" / "test_pairs_100.json")

    for bname, queries in benches.items():
        print(f"\n== {bname}: {len(queries)} queries, {sum(len(q['jobs']) for q in queries)} pairs")
        rows, raw = {}, {}
        for ename in ["random"] + names:
            sc = raw[ename] = score_queries(None if ename == "random" else reg.engines[ename], queries, rng)
            rows[ename] = {k: bootstrap_ci(sc[k]) for k in ("ndcg@5", "ndcg@10", "mrr")}
            rows[ename]["score_ms_p95"] = float(np.percentile(sc["ms"], 95))
            if ename != "tfidf" and "tfidf" in raw:
                rows[ename]["ndcg@5_minus_tfidf"] = paired_diff_ci(sc["ndcg@5"], raw["tfidf"]["ndcg@5"])
                rows[ename]["ndcg@5_minus_tfidf_job_ci"] = job_clustered_diff_ci(
                    queries, sc["scores"], raw["tfidf"]["scores"])
            print(f"  {ename:8s} NDCG@5 {fmt(*rows[ename]['ndcg@5'])}  MRR {fmt(*rows[ename]['mrr'])}"
                  + (f"  vs tfidf {fmt(*rows[ename]['ndcg@5_minus_tfidf'])}"
                     f" (jobs resampled: [{rows[ename]['ndcg@5_minus_tfidf_job_ci'][0]:.3f}, "
                     f"{rows[ename]['ndcg@5_minus_tfidf_job_ci'][1]:.3f}])"
                     if "ndcg@5_minus_tfidf" in rows[ename] else ""))
        results["benchmarks"][bname] = {"queries": len(queries), "results": rows}

    resumes = pd.read_parquet(s.processed_dir / "resumes_clean.parquet")
    sample = resumes[resumes["split"] == "test"]["raw_text"].head(latency_samples).tolist()
    results["rank_latency"] = {}
    for ename in names:
        results["rank_latency"][ename] = rank_latency(reg.engines[ename], sample)
        print(f"  rank_jobs {ename:6s} {results['rank_latency'][ename]}")

    cal = s.lgbm_calibration_path
    if "lgbm" in names and cal.exists():
        results["lgbm_training"] = json.loads(cal.read_text()).get("training")

    write_reports(results)
    return results


def write_reports(results: dict) -> None:
    docs = PROJECT_ROOT / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "benchmark_results.json").write_text(json.dumps(results, indent=2))
    lines = ["# Benchmark results", "",
             "Generated by `python -m backend.scripts.evaluate`. Values are means with 95% bootstrap CIs.",
             f"Indexed corpus: {results['corpus_distinct_jobs']:,} distinct jobs.", ""]
    titles = {
        "hf_test": "Human-labelled re-ranking (HF resume-job-fit test split, held-out jobs)",
        "legacy_locked_100": "Legacy locked 100 pairs (heuristic labels; for continuity only)",
    }
    for bname, b in results["benchmarks"].items():
        lines += [f"## {titles.get(bname, bname)}", "", f"{b['queries']} queries.", "",
                  "| Engine | NDCG@5 | NDCG@5 minus tfidf (paired) | same, jobs resampled | NDCG@10 | MRR (Good Fit) "
                  "| score p95 (ms) |",
                  "|---|---|---|---|---|---|---|"]
        for e, r in b["results"].items():
            diff = fmt(*r["ndcg@5_minus_tfidf"]) if "ndcg@5_minus_tfidf" in r else "-"
            jci = "[{:.3f}, {:.3f}]".format(*r["ndcg@5_minus_tfidf_job_ci"]) if "ndcg@5_minus_tfidf_job_ci" in r else "-"
            lines.append(f"| {e} | {fmt(*r['ndcg@5'])} | {diff} | {jci} | {fmt(*r['ndcg@10'])} | {fmt(*r['mrr'])} | "
                         f"{r['score_ms_p95']:.1f} |")
        lines.append("")
    lines += ["## `rank_jobs` latency over the full corpus (cold query cache)", "",
              "| Engine | p50 (ms) | p95 (ms) |", "|---|---|---|"]
    for e, r in results["rank_latency"].items():
        lines.append(f"| {e} | {r['p50_ms']:.1f} | {r['p95_ms']:.1f} |")
    tr = results.get("lgbm_training")
    if tr:
        cv = tr["cv"]
        lines += ["", "## `lgbm` model selection (HF train split only)", "",
                  f"{cv['folds']}-fold CV grouped by {cv['grouped_by']}, {len(cv['seeds'])} seeds, NDCG@5 with the "
                  "benchmark's query filter. The test split is not used for selection.", "",
                  f"Selected: **{tr['selected']}**, features `{', '.join(tr['features'])}`, re-rank encoder "
                  f"`{tr.get('rerank_encoder', '-')}`. Rule: {tr.get('selection_rule', 'best CV NDCG@5')}.", "",
                  "| Candidate | CV NDCG@5 | std over seeds |", "|---|---|---|"]
        for name, r in sorted(cv["results"].items(), key=lambda kv: -kv[1]["ndcg@5"]):
            lines.append(f"| {name} | {r['ndcg@5']:.4f} | {r['seed_std']:.4f} |")
    lines += ["", "## Reading the comparisons", "",
              "- *paired*: per-query differences against TF-IDF on the same resumes, bootstrapped over queries.",
              "- *jobs resampled*: the same difference with jobs bootstrapped instead. The test split has only 71",
              "  jobs shared by many queries, so this interval is about twice as wide and is the one to use when",
              "  asking whether a gain would hold on other jobs. An engine should only become the default when",
              "  this interval excludes zero.",
              "- *score p95* times `score_pairs` on unseen job texts, which are encoded on the fly; `rank_jobs` uses",
              "  precomputed job vectors."]
    (docs / "benchmark_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {docs / 'benchmark_results.md'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-queries", type=int, default=0)
    ap.add_argument("--latency-samples", type=int, default=30)
    a = ap.parse_args()
    main(a.max_queries, a.latency_samples)
