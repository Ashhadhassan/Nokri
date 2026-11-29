"""
Dense semantic retriever: MiniLM sentence embeddings + FAISS inner-product index
(cosine similarity on normalised vectors).
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import faiss
import numpy as np
import pandas as pd

from backend.src.config import MissingArtifactError, get_settings
from backend.src.nlp.embedder import Embedder, get_embedder
from backend.src.ranking.base import BaseJobRanker, build_results, to_score
from backend.src.ranking.corpus import META_COLUMNS, apply_filters, job_document_text


class FAISSDenseRetriever(BaseJobRanker):
    name = "faiss"

    def __init__(self, embedder: Optional[Embedder] = None):
        self.embedder = embedder or get_embedder()
        self.index: Optional[faiss.Index] = None
        self.meta: pd.DataFrame = pd.DataFrame(columns=META_COLUMNS)
        self.is_fitted = False

    # ------------------------------------------------------------------ fit
    def fit(self, docs: pd.DataFrame) -> "FAISSDenseRetriever":
        texts = [job_document_text(r) for r in docs.to_dict(orient="records")]
        vecs = self.embedder.encode(texts, batch_size=128)
        index = faiss.IndexFlatIP(vecs.shape[1])
        index.add(vecs)
        self.index = index
        self.meta = docs[META_COLUMNS].reset_index(drop=True)
        self.is_fitted = True
        return self

    # -------------------------------------------------------------- scoring
    def _check(self):
        if not self.is_fitted or self.index is None:
            raise RuntimeError("FAISS index is not loaded.")

    def score_pairs(self, resume_text: str, job_texts: Sequence[str]) -> np.ndarray:
        q = self.embedder.encode_query(resume_text)
        jobs = self.embedder.encode(list(job_texts))
        return to_score(jobs @ q)

    def search(self, resume_text: str, k: int, filters: Optional[Dict[str, Any]] = None):
        """Returns (row indices, cosine sims). Filtered searches stay exact via an ID selector."""
        self._check()
        q = self.embedder.encode_query(resume_text).reshape(1, -1)
        params = None
        if filters:
            allowed = np.flatnonzero(apply_filters(self.meta, filters).to_numpy()).astype(np.int64)
            if len(allowed) == 0:
                return np.array([], dtype=int), np.array([], dtype=np.float32)
            params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(allowed))
            k = min(k, len(allowed))
        k = min(k, self.index.ntotal)
        sims, idx = self.index.search(q, k, params=params)
        keep = idx[0] >= 0
        return idx[0][keep], sims[0][keep]

    def rank_jobs(
        self, resume_text: str, top_k: int = 10, filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        idx, sims = self.search(resume_text, top_k, filters)
        return build_results(self.meta, idx, to_score(sims))

    @property
    def total_indexed(self) -> int:
        return len(self.meta)

    # ------------------------------------------------------------ persist
    def save(self, index_path: Optional[Path] = None, meta_path: Optional[Path] = None) -> None:
        s = get_settings()
        index_path, meta_path = Path(index_path or s.faiss_index_path), Path(meta_path or s.faiss_meta_path)
        index_path.parent.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(index_path))
        self.meta.to_parquet(meta_path, index=False)

    @classmethod
    def load(cls, index_path: Optional[Path] = None, meta_path: Optional[Path] = None,
             embedder: Optional[Embedder] = None) -> "FAISSDenseRetriever":
        s = get_settings()
        index_path, meta_path = Path(index_path or s.faiss_index_path), Path(meta_path or s.faiss_meta_path)
        for p in (index_path, meta_path):
            if not p.exists():
                raise MissingArtifactError(p)
        meta = pd.read_parquet(meta_path)
        if "required_years" not in meta.columns:
            raise MissingArtifactError(meta_path, reason="is in an outdated format")
        r = cls(embedder=embedder)
        # Memory-map the index so several worker processes share the same pages.
        try:
            r.index = faiss.read_index(str(index_path), faiss.IO_FLAG_MMAP | faiss.IO_FLAG_READ_ONLY)
        except Exception:
            r.index = faiss.read_index(str(index_path))
        meta["skills"] = meta["skills"].apply(lambda v: list(v) if v is not None else [])
        r.meta = meta
        r.is_fitted = True
        return r
