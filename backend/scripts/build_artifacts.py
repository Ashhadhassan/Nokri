"""
Builds every serving artifact from data/processed:

    models/tfidf_ranker.pkl        TF-IDF vectorizer + matrix over distinct jobs
    models/faiss_index.bin         MiniLM embeddings of the same jobs
    models/faiss_metadata.parquet  job metadata, row-aligned with both indexes
    models/score_calibration.json  per-engine score distribution for fit bands
                                   (backend/src/matching/fit.py)

Usage (from the repo root):
    python -m backend.scripts.build_artifacts            # TF-IDF + FAISS
    python -m backend.scripts.build_artifacts --no-dense # TF-IDF only (no model download)

The LightGBM re-ranker is trained separately: python -m backend.scripts.train_ranker
"""

import argparse
import time

import pandas as pd

from backend.src.config import get_settings
from backend.src.ranking.corpus import prepare_corpus
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker


def build(dense: bool = True) -> None:
    s = get_settings()
    t0 = time.time()
    raw = pd.read_parquet(s.jobs_path)
    docs = prepare_corpus(raw)
    print(f"Corpus: {len(raw):,} postings -> {len(docs):,} distinct jobs after content de-duplication")

    tfidf = TFIDFJobRanker().fit(docs)
    print(f"TF-IDF: vocab={len(tfidf.vectorizer.vocabulary_):,} saved to {tfidf.save()}")

    if dense:
        from backend.src.ranking.faiss_retriever import FAISSDenseRetriever

        retriever = FAISSDenseRetriever().fit(docs)
        retriever.save()
        print(f"FAISS: {retriever.index.ntotal:,} vectors saved to {s.faiss_index_path}")

    calibrate(dense)
    print(f"Done in {time.time() - t0:.1f}s")


def calibrate(dense: bool = True) -> None:
    """Recompute the fit-band score calibration of every engine that loads (lgbm
    too, when it has been trained). Engines that fail to load are skipped."""
    from backend.src.engines import load_engines
    from backend.src.matching.fit import calibration_for

    reg = load_engines(with_dense=dense, calibrate=False)
    for name, engine in reg.engines.items():
        cal = calibration_for(engine, persist=True, force=True)
        print(f"Calibration {name}: median {cal.quantiles[50]:.2f}, p90 {cal.quantiles[90]:.2f} "
              f"-> {get_settings().score_calibration_path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-dense", action="store_true", help="skip the FAISS index (no embedding model needed)")
    build(dense=not ap.parse_args().no_dense)
