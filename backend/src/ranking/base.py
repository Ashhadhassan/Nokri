"""
Contract shared by every job ranker (TF-IDF, FAISS dense retriever, LightGBM re-ranker).
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd


class BaseJobRanker(ABC):
    name: str = "base"

    @abstractmethod
    def score_pairs(self, resume_text: str, job_texts: Sequence[str]) -> np.ndarray:
        """Scores (0-100) of one resume against several job texts."""

    def score_pair(self, resume_text: str, job_description: str) -> float:
        return float(self.score_pairs(resume_text, [job_description])[0])

    @abstractmethod
    def rank_jobs(
        self, resume_text: str, top_k: int = 10, filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Top-k jobs from the indexed corpus, best first.

        Each item has: rank, job_id, title, company, location, score (0-100),
        skills, posting_count, role, experience. ``filters`` may contain
        location/company/title/role substrings; filtered searches still return up to ``top_k`` results.
        """


def to_score(sim: np.ndarray) -> np.ndarray:
    """Cosine similarity -> 0-100 score."""
    return np.round(np.clip(np.asarray(sim, dtype=np.float64) * 100.0, 0.0, 100.0), 2)


def build_results(meta: pd.DataFrame, indices: Sequence[int], scores: Sequence[float]) -> List[Dict[str, Any]]:
    out = []
    for rank, (idx, score) in enumerate(zip(indices, scores), start=1):
        row = meta.iloc[int(idx)]
        out.append({
            "rank": rank,
            "job_id": str(row["job_id"]),
            "title": row["title"],
            "company": row["company"],
            "location": row["location"],
            "score": round(float(score), 2),
            "skills": list(row["skills"]) if row["skills"] is not None else [],
            "posting_count": int(row.get("posting_count", 1)),
            "role": row.get("role"),
            "experience": row.get("experience"),
        })
    return out


def top_k_indices(scores: np.ndarray, k: int, mask: Optional[np.ndarray] = None) -> np.ndarray:
    scores = np.asarray(scores, dtype=np.float64).copy()
    if mask is not None:
        scores[~mask] = -np.inf
        k = min(k, int(mask.sum()))
    k = min(k, len(scores))
    if k <= 0:
        return np.array([], dtype=int)
    part = np.argpartition(-scores, k - 1)[:k]
    return part[np.argsort(-scores[part], kind="stable")]
