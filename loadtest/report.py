"""
Prints the Markdown tables used in docs/performance.md from the JSON files in
loadtest/results/.

    python -m loadtest.report
"""

import json
from pathlib import Path

RES = Path(__file__).resolve().parent / "results"


def bench_table(path: Path) -> str:
    d = json.loads(path.read_text())["results"]
    out = ["| backend | load (s) | private MB after load | after 200-text batch | encode 1 resume p50 / p95 (ms) "
           "| encode 64 (ms) | faiss rank p50 / p95 | lgbm rank p50 / p95 | tfidf rank p50 |",
           "|---|---|---|---|---|---|---|---|---|"]
    for n, r in d.items():
        rk = r["rank_ms"]
        out.append(f"| {n} | {r['load_s']:.1f} | {r.get('private_loaded_mb', r['rss_loaded_mb']):.0f} "
                   f"| {r.get('private_end_mb', r['rss_end_mb']):.0f} "
                   f"| {r['encode_single_ms']['p50']:.0f} / {r['encode_single_ms']['p95']:.0f} "
                   f"| {r['encode_batch64_ms']:.0f} | {rk['faiss']['p50']:.0f} / {rk['faiss']['p95']:.0f} "
                   f"| {rk['lgbm']['p50']:.0f} / {rk['lgbm']['p95']:.0f} | {rk['tfidf']['p50']:.1f} |")
    return "\n".join(out)


def agreement_table(path: Path) -> str:
    d = json.loads(path.read_text())["results"]
    out = ["| backend | mean cos vs torch | min cos | overlap@10 faiss | overlap@10 lgbm |", "|---|---|---|---|---|"]
    for n, r in d.items():
        c, o = r["cos_vs_torch"], r["overlap10_vs_torch"]
        out.append(f"| {n} | {c['mean']:.4f} | {c['min']:.4f} | {o['faiss']:.3f} | {o['lgbm']:.3f} |")
    return "\n".join(out)


def quality_table(path: Path) -> str:
    d = json.loads(path.read_text())
    out = ["| benchmark | engine | backend | NDCG@10 [95% CI] | MRR [95% CI] |", "|---|---|---|---|---|"]
    for bname in next(iter(d.values()))["benchmarks"]:
        for eng in ("faiss", "lgbm"):
            for n, r in d.items():
                m = r["benchmarks"][bname]["results"][eng]
                nd, mr = m["ndcg@10"], m["mrr"]
                out.append(f"| {bname} | {eng} | {n} | {nd[0]:.3f} [{nd[1]:.3f}, {nd[2]:.3f}] "
                           f"| {mr[0]:.3f} [{mr[1]:.3f}, {mr[2]:.3f}] |")
    return "\n".join(out)


def load_tables(path: Path) -> str:
    rows = json.loads(path.read_text())
    out = []
    for cpus in sorted({r["cpus"] for r in rows}):
        out += [f"\n**{cpus} vCPU**\n",
                "| workers | backend | users | total RPS | /rank RPS | /rank p50 / p95 (ms) | /match p50 / p95 (ms) "
                "| errors | server MB | host CPU |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for r in sorted((r for r in rows if r["cpus"] == cpus), key=lambda r: (r["workers"], r["backend"], r["users"])):
            s = r["stats"]
            rank = [v for k, v in s.items() if k.startswith("/rank")]
            match = [v for k, v in s.items() if k.startswith("/match")]

            def pooled(vs, key):  # request-weighted mean of per-engine percentiles (engines are similar)
                n = sum(v["requests"] for v in vs)
                return sum(v[key] * v["requests"] for v in vs) / n if n else 0.0

            agg = s["Aggregated"]
            out.append(f"| {r['workers']} | {r['backend']} | {r['users']} | {agg['rps']:.1f} "
                       f"| {sum(v['rps'] for v in rank):.1f} | {pooled(rank, 'p50'):.0f} / {pooled(rank, 'p95'):.0f} "
                       f"| {pooled(match, 'p50'):.0f} / {pooled(match, 'p95'):.0f} | {agg['failures']} "
                       f"| {r['mem_after_mb']} | {r.get('host', {}).get('cpu_pct', float('nan')):.0f}% |")
    return "\n".join(out)


def main() -> None:
    for title, fn, f in (("Embedder benchmark, 1 thread", bench_table, "bench_threads1.json"),
                         ("Embedder benchmark, all cores", bench_table, "bench_threads_all.json"),
                         ("Agreement with torch", agreement_table, "bench_threads1.json"),
                         ("Ranking quality by backend", quality_table, "quality_by_backend.json"),
                         ("Load test", load_tables, "loadtest_results.json")):
        p = RES / f
        if p.exists():
            print(f"\n### {title}\n\n{fn(p)}")


if __name__ == "__main__":
    main()
