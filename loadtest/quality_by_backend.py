"""
Re-runs the ranking-quality benchmark (``backend.scripts.evaluate``) with each
embedding backend, without touching ``docs/benchmark_results.*``, so a backend
switch can be judged on NDCG/MRR and not only on embedding agreement.

    python -m loadtest.quality_by_backend --out loadtest/results/quality_by_backend.json
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from loadtest.bench_embedder import VARIANTS

_CHILD = (
    "import json, backend.scripts.evaluate as ev\n"
    "ev.write_reports = lambda r: None\n"
    "r = ev.main()\n"
    "print('@@RESULT@@' + json.dumps(r))\n"
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variants", default="torch,onnx-int8")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    out = {}
    for name in a.variants.split(","):
        env = {**os.environ, **VARIANTS[name], "HF_HUB_OFFLINE": "1"}
        p = subprocess.run([sys.executable, "-c", _CHILD], env=env, capture_output=True, text=True, check=True)
        line = next(x for x in p.stdout.splitlines() if x.startswith("@@RESULT@@"))
        out[name] = json.loads(line[len("@@RESULT@@"):])
    for bname in next(iter(out.values()))["benchmarks"]:
        print(f"\n{bname}")
        for name, r in out.items():
            for eng in ("faiss", "lgbm"):
                m = r["benchmarks"][bname]["results"][eng]
                print(f"  {name:<10} {eng:<6} NDCG@5 {m['ndcg@5'][0]:.3f}  NDCG@10 {m['ndcg@10'][0]:.3f}  "
                      f"MRR {m['mrr'][0]:.3f}")
    if a.out:
        a.out.write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
