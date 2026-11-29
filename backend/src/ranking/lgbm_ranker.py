"""
Two-stage ranker.

Stage 1 (hybrid retrieval): the union of FAISS dense top-N and TF-IDF lexical
top-N candidates.
Stage 2: a LightGBM LambdaRank model re-orders candidates using the features in
``ranking.features``. Raw model scores are mapped to 0-100 by one isotonic
calibration curve, used for both ``score_pair`` and ``rank_jobs`` so the same
pair always gets the same score.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import lightgbm as lgb
import numpy as np
import pandas as pd

from backend.src.config import MissingArtifactError, get_settings
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.parser.resume_parser import estimate_experience_years
from backend.src.ranking.base import BaseJobRanker, build_results, top_k_indices
from backend.src.ranking.corpus import apply_filters
from backend.src.ranking.faiss_retriever import FAISSDenseRetriever
from backend.src.ranking.features import FEATURE_NAMES, build_features, required_years
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker


def pair_feature_matrix(resume_text: str, job_texts: Sequence[str], embedder, tfidf: TFIDFJobRanker) -> np.ndarray:
    """Features for one resume against free-text jobs. Used by training, evaluation and ``score_pairs``."""
    job_texts = list(job_texts)
    q = embedder.encode_query(resume_text)
    sem = embedder.encode_many_cached(job_texts) @ q
    res_vec = tfidf.transform(resume_text)
    lex = (tfidf.vectorizer.transform(job_texts) @ res_vec.T).toarray().ravel()
    return build_features(
        semantic_sims=sem,
        tfidf_sims=lex,
        resume_skills=extract_skills_from_text(resume_text),
        job_skills=[extract_skills_from_text(t) for t in job_texts],
        resume_years=estimate_experience_years(resume_text),
        job_required_years=[required_years(t) for t in job_texts],
    )


class ScoreCalibrator:
    """Platt scaling: score = 100 * sigmoid(a * raw + b), fitted on validation data.

    Strictly increasing (a > 0), so it never changes the model's ordering. A
    step-wise isotonic curve was tried first; it flattened most candidates onto
    the same score and destroyed the ranking.
    """

    def __init__(self, a: float, b: float):
        if a <= 0:
            raise ValueError("calibration slope must be positive")
        self.a, self.b = float(a), float(b)

    def __call__(self, raw) -> np.ndarray:
        z = self.a * np.asarray(raw, dtype=np.float64) + self.b
        return np.round(100.0 / (1.0 + np.exp(-z)), 2)

    def to_json(self, path: Path) -> None:
        Path(path).write_text(json.dumps({"method": "platt", "a": self.a, "b": self.b}))

    @classmethod
    def from_json(cls, path: Path) -> "ScoreCalibrator":
        d = json.loads(Path(path).read_text())
        if d.get("method") != "platt":
            raise MissingArtifactError(Path(path), reason="is in an outdated format")
        return cls(d["a"], d["b"])


class TwoStageLGBMRanker(BaseJobRanker):
    name = "lgbm"

    def __init__(self, retriever: FAISSDenseRetriever, tfidf: TFIDFJobRanker,
                 booster: lgb.Booster, calibrator: ScoreCalibrator,
                 candidates: Optional[int] = None):
        self.retriever = retriever
        self.tfidf = tfidf
        self.booster = booster
        self.calibrator = calibrator
        self.candidates = candidates or get_settings().rerank_candidates
        if list(retriever.meta["job_id"]) != list(tfidf.meta["job_id"]):
            raise ValueError("FAISS and TF-IDF artifacts were built from different corpora; rebuild both.")
        self.meta = tfidf.meta
        # Precomputed from job_document_text at build time (see ranking.corpus), so
        # score_pair(resume, job_document_text(job)) and rank_jobs agree.
        self._job_years = [None if pd.isna(v) else float(v) for v in self.meta["required_years"]]
        if booster.num_feature() != len(FEATURE_NAMES):
            raise MissingArtifactError(get_settings().lgbm_path, reason="was trained with a different feature set")

    @classmethod
    def load(cls, retriever: FAISSDenseRetriever, tfidf: TFIDFJobRanker,
             model_path: Optional[Path] = None, calibration_path: Optional[Path] = None) -> "TwoStageLGBMRanker":
        s = get_settings()
        model_path, calibration_path = Path(model_path or s.lgbm_path), Path(calibration_path or s.lgbm_calibration_path)
        for p in (model_path, calibration_path):
            if not p.exists():
                raise MissingArtifactError(p)
        return cls(retriever, tfidf, lgb.Booster(model_file=str(model_path)), ScoreCalibrator.from_json(calibration_path))

    # -------------------------------------------------------------- scoring
    def _predict(self, X: np.ndarray) -> np.ndarray:
        return self.calibrator(self.booster.predict(X))

    def score_pairs(self, resume_text: str, job_texts: Sequence[str]) -> np.ndarray:
        return self._predict(pair_feature_matrix(resume_text, job_texts, self.retriever.embedder, self.tfidf))

    def rank_jobs(
        self, resume_text: str, top_k: int = 10, filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        # Stage 1: hybrid candidate generation.
        dense_idx, _ = self.retriever.search(resume_text, self.candidates, filters)
        res_vec = self.tfidf.transform(resume_text)
        lex_all = self.tfidf.similarities_to_corpus(res_vec)
        mask = apply_filters(self.meta, filters).to_numpy() if filters else None
        lex_idx = top_k_indices(lex_all, self.candidates, mask)
        cand = np.unique(np.concatenate([dense_idx, lex_idx]).astype(int))
        if len(cand) == 0:
            return []

        # Stage 2: features for every candidate in one pass.
        q = self.retriever.embedder.encode_query(resume_text)
        sem = np.asarray([self.retriever.index.reconstruct(int(i)) for i in cand]) @ q
        X = build_features(
            semantic_sims=sem,
            tfidf_sims=lex_all[cand],
            resume_skills=extract_skills_from_text(resume_text),
            job_skills=[self.meta.at[int(i), "skills"] for i in cand],
            resume_years=estimate_experience_years(resume_text),
            job_required_years=[self._job_years[int(i)] for i in cand],
        )
        raw = self.booster.predict(X)
        order = np.argsort(-raw, kind="stable")[:top_k]
        return build_results(self.meta, cand[order], self.calibrator(raw[order]))

    @property
    def total_indexed(self) -> int:
        return len(self.meta)
