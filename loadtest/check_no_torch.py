"""
Proves the ONNX serving path needs neither torch nor transformers: blocks those
imports, then loads every engine with ``MATCHER_EMBEDDING_BACKEND=onnx`` and
ranks one resume.

    python -m loadtest.check_no_torch
"""

import os
import sys

BLOCKED = ("torch", "transformers", "sentence_transformers")


class _Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"{name} is blocked by check_no_torch")
        return None


def main() -> None:
    sys.meta_path.insert(0, _Block())
    os.environ["MATCHER_EMBEDDING_BACKEND"] = "onnx"
    os.environ.setdefault("MATCHER_EMBEDDING_ONNX_QUANTIZED", "true")
    from backend.src.engines import load_engines
    from backend.tests.conftest import RESUME

    reg = load_engines()
    assert {"tfidf", "faiss", "lgbm"} <= set(reg.engines), reg.errors
    for name in ("faiss", "lgbm"):
        top = reg.engines[name].rank_jobs(RESUME, top_k=3)
        print(name, [(r["title"], r["score"]) for r in top])
    loaded = sorted(m for m in sys.modules if m.split(".")[0] in BLOCKED)
    assert not loaded, loaded
    print("OK: all engines served without", ", ".join(BLOCKED))


if __name__ == "__main__":
    main()
