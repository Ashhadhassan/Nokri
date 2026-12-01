"""
In-process benchmark of the embedding backends: encode latency, ``rank_jobs``
latency for the faiss and lgbm engines, process memory, and agreement with
the torch backend (embedding cosine, top-10 overlap).

    python -m loadtest.bench_embedder                    # all variants, all cores
    python -m loadtest.bench_embedder --threads 1        # simulate a 1 vCPU container
    python -m loadtest.bench_embedder --out results.json

Each variant runs in its own subprocess so the memory numbers are not polluted
by the other backends. Needs the serving artifacts
(``python -m backend.scripts.build_artifacts``) and the ONNX export
(``python -m backend.scripts.export_onnx``).
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

VARIANTS = {
    "torch": {"MATCHER_EMBEDDING_BACKEND": "torch"},
    "onnx-fp32": {"MATCHER_EMBEDDING_BACKEND": "onnx", "MATCHER_EMBEDDING_ONNX_QUANTIZED": "false"},
    "onnx-int8": {"MATCHER_EMBEDDING_BACKEND": "onnx", "MATCHER_EMBEDDING_ONNX_QUANTIZED": "true"},
}


def _rss_mb() -> float:
    import psutil

    return psutil.Process().memory_info().rss / 2**20


def _private_mb() -> float:
    """Committed private memory (Windows) or USS; unlike RSS it is not trimmed under memory pressure."""
    import psutil

    p = psutil.Process()
    return (getattr(p.memory_info(), "private", None) or p.memory_full_info().uss) / 2**20


def _pct(xs, q) -> float:
    return float(np.percentile(np.asarray(xs) * 1000.0, q))


def _resumes(n: int, offset: int = 0):
    import pandas as pd

    from backend.src.config import get_settings

    df = pd.read_parquet(get_settings().processed_dir / "resumes_clean.parquet")
    return df["raw_text"].astype(str).iloc[offset:offset + n].tolist()


def worker(n_rank: int, n_agree: int) -> dict:
    """Runs inside the subprocess; settings come from the environment."""
    rss0 = _rss_mb()
    t0 = time.perf_counter()
    from backend.src.engines import load_engines

    reg = load_engines()
    load_s = time.perf_counter() - t0
    rss_loaded, priv_loaded = _rss_mb(), _private_mb()
    faiss_r, lgbm = reg.engines["faiss"], reg.engines["lgbm"]
    emb = faiss_r.embedder

    texts = _resumes(n_agree)
    # Encode latency (bypasses the query cache).
    single = []
    for t in texts[:40]:
        s = time.perf_counter()
        emb.encode([t])
        single.append(time.perf_counter() - s)
    batch = []
    for _ in range(3):
        s = time.perf_counter()
        emb.encode(texts[:64], batch_size=32)
        batch.append(time.perf_counter() - s)

    # rank_jobs on unseen resumes (cold query cache = the realistic first request).
    rank_texts = _resumes(n_rank, offset=n_agree)
    lat = {}
    for name, eng in (("faiss", faiss_r), ("lgbm", lgbm)):
        emb._cache.clear()
        xs = []
        for t in rank_texts:
            s = time.perf_counter()
            eng.rank_jobs(t, top_k=10)
            xs.append(time.perf_counter() - s)
        lat[name] = {"p50": _pct(xs, 50), "p95": _pct(xs, 95), "mean": float(np.mean(xs) * 1000)}
    emb._cache.clear()
    tfidf_xs = []
    for t in rank_texts:
        s = time.perf_counter()
        reg.engines["tfidf"].rank_jobs(t, top_k=10)
        tfidf_xs.append(time.perf_counter() - s)
    lat["tfidf"] = {"p50": _pct(tfidf_xs, 50), "p95": _pct(tfidf_xs, 95), "mean": float(np.mean(tfidf_xs) * 1000)}

    vecs = emb.encode(texts)
    top10 = {name: [[r["job_id"] for r in eng.rank_jobs(t, top_k=10)] for t in texts]
             for name, eng in (("faiss", faiss_r), ("lgbm", lgbm))}
    return {
        "backend": emb.backend, "quantized": emb.onnx_quantized, "threads": emb.num_threads,
        "load_s": load_s, "rss_start_mb": rss0, "rss_loaded_mb": rss_loaded, "rss_end_mb": _rss_mb(),
        "private_loaded_mb": priv_loaded, "private_end_mb": _private_mb(),
        "encode_single_ms": {"p50": _pct(single, 50), "p95": _pct(single, 95)},
        "encode_batch64_ms": float(np.median(batch) * 1000),
        "rank_ms": lat,
        "torch_imported": "torch" in sys.modules,
        "_vecs": vecs.tolist(), "_top10": top10,
    }


def run_variant(name: str, threads: int, n_rank: int, n_agree: int) -> dict:
    env = {**os.environ, **VARIANTS[name], "MATCHER_EMBEDDING_NUM_THREADS": str(threads),
           "HF_HUB_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"}
    if threads > 0:
        env.update(OMP_NUM_THREADS=str(threads), MKL_NUM_THREADS=str(threads))
    out = subprocess.run([sys.executable, "-m", "loadtest.bench_embedder", "--worker",
                          "--n-rank", str(n_rank), "--n-agree", str(n_agree)],
                         env=env, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"{name} failed:\n{out.stderr[-3000:]}")
    return json.loads(out.stdout.strip().splitlines()[-1])


def _overlap(a, b) -> float:
    return float(np.mean([len(set(x) & set(y)) / max(len(x), 1) for x, y in zip(a, b)]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--threads", type=int, default=0, help="intra-op threads (0 = all cores)")
    ap.add_argument("--n-rank", type=int, default=60, help="resumes timed per engine")
    ap.add_argument("--n-agree", type=int, default=200, help="resumes for embedding/ranking agreement")
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker:
        print(json.dumps(worker(a.n_rank, a.n_agree)))
        return

    names = a.variants.split(",")
    res = {n: run_variant(n, a.threads, a.n_rank, a.n_agree) for n in names}
    ref = res.get("torch")
    rows = []
    for n, r in res.items():
        row = {k: v for k, v in r.items() if not k.startswith("_")}
        if ref is not None:
            cos = np.sum(np.asarray(r["_vecs"]) * np.asarray(ref["_vecs"]), axis=1)
            row["cos_vs_torch"] = {"mean": float(cos.mean()), "min": float(cos.min())}
            row["overlap10_vs_torch"] = {e: _overlap(r["_top10"][e], ref["_top10"][e]) for e in ("faiss", "lgbm")}
        rows.append((n, row))

    print(f"threads={a.threads or 'all'}  cpu_count={os.cpu_count()}")
    hdr = (f"{'variant':<10} {'load s':>6} {'priv MB':>7} {'end MB':>7} {'enc1 p50':>8} {'enc64':>7} "
           f"{'faiss p50/p95':>14} {'lgbm p50/p95':>14} {'cos':>7} {'ov@10 f/l':>10}")
    print(hdr)
    for n, r in rows:
        rk = r["rank_ms"]
        cos = r.get("cos_vs_torch", {}).get("mean", float("nan"))
        ov = r.get("overlap10_vs_torch", {})
        print(f"{n:<10} {r['load_s']:6.1f} {r['private_loaded_mb']:7.0f} {r['private_end_mb']:7.0f} {r['encode_single_ms']['p50']:8.1f} "
              f"{r['encode_batch64_ms']:7.0f} {rk['faiss']['p50']:6.1f}/{rk['faiss']['p95']:<7.1f} "
              f"{rk['lgbm']['p50']:6.1f}/{rk['lgbm']['p95']:<7.1f} {cos:7.4f} "
              f"{ov.get('faiss', float('nan')):.3f}/{ov.get('lgbm', float('nan')):.3f}")
    if a.out:
        a.out.write_text(json.dumps({"threads": a.threads, "results": dict(rows)}, indent=2))


if __name__ == "__main__":
    main()
