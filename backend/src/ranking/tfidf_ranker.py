"""
TF-IDF lexical ranker: scikit-learn TfidfVectorizer plus cosine similarity
(a sparse dot product, since rows are L2-normalised).
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from backend.src.config import MissingArtifactError, get_settings
from backend.src.ranking.base import BaseJobRanker, build_results, to_score, top_k_indices
from backend.src.ranking.corpus import META_COLUMNS, apply_filters, job_document_text

ARTIFACT_VERSION = 3


class TFIDFJobRanker(BaseJobRanker):
    name = "tfidf"

    def __init__(self, max_features: int = 30000, ngram_range: tuple = (1, 2)):
        self.vectorizer = TfidfVectorizer(
            max_features=max_features, ngram_range=ngram_range, stop_words="english", sublinear_tf=True
        )
        self.job_matrix = None
        self.meta: pd.DataFrame = pd.DataFrame(columns=META_COLUMNS)
        self.is_fitted = False

    # ------------------------------------------------------------------ fit
    def fit(self, docs: pd.DataFrame) -> "TFIDFJobRanker":
        """Fit on a prepared corpus (see ranking.corpus.prepare_corpus)."""
        corpus = [job_document_text(r) for r in docs.to_dict(orient="records")]
        self.job_matrix = self.vectorizer.fit_transform(corpus).tocsr()
        self.meta = docs[META_COLUMNS].reset_index(drop=True)
        self.is_fitted = True
        return self

    # -------------------------------------------------------------- scoring
    def _check(self):
        if not self.is_fitted:
            raise RuntimeError("TFIDFJobRanker is not fitted.")

    def transform(self, text: str):
        self._check()
        return self.vectorizer.transform([text])

    def score_pairs(self, resume_text: str, job_texts: Sequence[str]) -> np.ndarray:
        res = self.transform(resume_text)
        jobs = self.vectorizer.transform(list(job_texts))
        return to_score((jobs @ res.T).toarray().ravel())

    def similarities_to_corpus(self, resume_vec, rows: Optional[Sequence[int]] = None) -> np.ndarray:
        """Cosine similarity (0-1) of a transformed resume against corpus rows."""
        matrix = self.job_matrix if rows is None else self.job_matrix[np.asarray(rows, dtype=int)]
        return (matrix @ resume_vec.T).toarray().ravel()

    def rank_jobs(
        self, resume_text: str, top_k: int = 10, filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        sims = self.similarities_to_corpus(self.transform(resume_text))
        mask = apply_filters(self.meta, filters).to_numpy() if filters else None
        idx = top_k_indices(sims, top_k, mask)
        return build_results(self.meta, idx, to_score(sims[idx]))

    @property
    def total_indexed(self) -> int:
        return len(self.meta)

    # ------------------------------------------------------------ persist
    def save(self, path: Optional[Path] = None) -> Path:
        path = Path(path or get_settings().tfidf_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"version": ARTIFACT_VERSION, "vectorizer": self.vectorizer,
             "matrix": self.job_matrix, "meta": self.meta},
            path,
        )
        return path

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "TFIDFJobRanker":
        path = Path(path or get_settings().tfidf_path)
        if not path.exists():
            raise MissingArtifactError(path)
        blob = joblib.load(path)
        if not isinstance(blob, dict) or blob.get("version") != ARTIFACT_VERSION:
            raise MissingArtifactError(path, reason="is in an outdated format")
        model = cls.__new__(cls)
        model.vectorizer = blob["vectorizer"]
        model.job_matrix = blob["matrix"]
        model.meta = blob["meta"]
        model.is_fitted = True
        return model
