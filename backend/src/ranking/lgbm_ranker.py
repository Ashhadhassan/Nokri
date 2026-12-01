"""
Two-stage ranker.

Stage 1 (hybrid retrieval): the union of TF-IDF lexical top-N and dense top-N
candidates. Dense candidates come from the re-rank encoder (bge-small) when the
model uses it, and from the FAISS MiniLM index otherwise (or when the model
also uses ``semantic_sim``).
Stage 2: a LightGBM LambdaRank model re-orders candidates. The model file lists
the features it was trained on (a subset of ``ranking.features.FEATURE_NAMES``);
only those are fed to it. Raw scores are mapped to 0-100 by one Platt curve,
used for both ``score_pair`` and ``rank_jobs`` so the same pair always gets the
same score.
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
from backend.src.ranking.corpus import apply_filters, job_document_text, prepare_corpus
from backend.src.ranking.faiss_retriever import FAISSDenseRetriever
from backend.src.ranking.features import FEATURE_NAMES, build_features, required_years
from backend.src.ranking.rerank_encoder import JobVectorStore, get_rerank_encoder
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker


def pair_feature_matrix(resume_text: str, job_texts: Sequence[str], embedder, tfidf: TFIDFJobRanker,
                        job_vectors: Optional[JobVectorStore] = None,
                        needed: Optional[Sequence[str]] = None) -> np.ndarray:
    """All ``FEATURE_NAMES`` for one resume against free-text jobs.

    Used by training, evaluation and ``score_pairs``. ``bge_sim`` is NaN unless
    ``job_vectors`` (re-rank encoder store) is given; ``semantic_sim`` is NaN
    when ``needed`` is given and does not contain it (skips a MiniLM pass).
    """
    job_texts = list(job_texts)
    if needed is None or "semantic_sim" in needed:
        sem = embedder.encode_many_cached(job_texts) @ embedder.encode_query(resume_text)
    else:
        sem = np.full(len(job_texts), np.nan)
    res_vec = tfidf.transform(resume_text)
    lex = (tfidf.vectorizer.transform(job_texts) @ res_vec.T).toarray().ravel()
    bge = None
    if job_vectors is not None:
        bge = job_vectors.get(job_texts) @ job_vectors.encoder.encode_query(resume_text)
    return build_features(
        semantic_sims=sem,
        tfidf_sims=lex,
        resume_skills=extract_skills_from_text(resume_text),
        job_skills=[extract_skills_from_text(t) for t in job_texts],
        resume_years=estimate_experience_years(resume_text),
        job_required_years=[required_years(t) for t in job_texts],
        bge_sims=bge,
    )


def load_booster(path: Path) -> lgb.Booster:
    """Load a LightGBM text model, tolerating CRLF line endings.

    A Windows checkout with ``core.autocrlf=true`` rewrites the committed model
    with CRLF, which LightGBM's parser rejects ("expect a tree here").
    """
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    return lgb.Booster(model_str=text)


def corpus_job_texts(meta: pd.DataFrame) -> List[str]:
    """``job_document_text`` for every indexed job, row-aligned with ``meta``."""
    docs = prepare_corpus(pd.read_parquet(get_settings().jobs_path))
    by_id = {str(r["job_id"]): job_document_text(r) for r in docs.to_dict(orient="records")}
    missing = [j for j in meta["job_id"].astype(str) if j not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} indexed jobs are not in {get_settings().jobs_path}; rebuild the indexes.")
    return [by_id[j] for j in meta["job_id"].astype(str)]


class ScoreCalibrator:
    """Platt scaling: score = 100 * sigmoid(a * raw + b), fitted on out-of-fold predictions.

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
                 candidates: Optional[int] = None, job_texts: Optional[Sequence[str]] = None,
                 job_vectors: Optional[JobVectorStore] = None):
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

        self.model_features = list(booster.feature_name())
        if not set(self.model_features) <= set(FEATURE_NAMES):
            raise MissingArtifactError(get_settings().lgbm_path, reason="was trained with a different feature set")
        self._cols = [FEATURE_NAMES.index(f) for f in self.model_features]

        self.job_vectors: Optional[JobVectorStore] = None
        self._job_bge: Optional[np.ndarray] = None
        if "bge_sim" in self.model_features:
            self.job_vectors = job_vectors or JobVectorStore(get_rerank_encoder())
            try:  # load the encoder now: a missing model must disable this engine, not break the API
                _ = self.job_vectors.encoder.model
            except Exception as e:
                raise MissingArtifactError(Path(self.job_vectors.encoder.model_name),
                                           reason=f"(re-rank encoder) could not be loaded: {e}") from e
            texts = list(job_texts) if job_texts is not None else corpus_job_texts(self.meta)
            if len(texts) != len(self.meta):
                raise ValueError("job_texts must be row-aligned with the indexed corpus")
            self.job_vectors.add(texts)
            self._job_bge = self.job_vectors.get(texts)

    @classmethod
    def load(cls, retriever: FAISSDenseRetriever, tfidf: TFIDFJobRanker,
             model_path: Optional[Path] = None, calibration_path: Optional[Path] = None,
             **kwargs) -> "TwoStageLGBMRanker":
        s = get_settings()
        model_path, calibration_path = Path(model_path or s.lgbm_path), Path(calibration_path or s.lgbm_calibration_path)
        for p in (model_path, calibration_path):
            if not p.exists():
                raise MissingArtifactError(p)
        booster = load_booster(model_path)
        if "bge_sim" in booster.feature_name():
            enc = get_rerank_encoder()
            trained = (json.loads(calibration_path.read_text()).get("training") or {}).get("rerank_encoder")
            if trained != f"{enc.model_name}@{enc.max_tokens}":
                raise MissingArtifactError(model_path, reason=f"was trained with re-rank encoder {trained}, not "
                                                              f"{enc.model_name}@{enc.max_tokens}")
        return cls(retriever, tfidf, booster, ScoreCalibrator.from_json(calibration_path), **kwargs)

    # -------------------------------------------------------------- scoring
    def _raw(self, X_full: np.ndarray) -> np.ndarray:
        return self.booster.predict(X_full[:, self._cols])

    def score_pairs(self, resume_text: str, job_texts: Sequence[str]) -> np.ndarray:
        X = pair_feature_matrix(resume_text, job_texts, self.retriever.embedder, self.tfidf, self.job_vectors,
                                needed=self.model_features)
        return self.calibrator(self._raw(X))

    def rank_jobs(
        self, resume_text: str, top_k: int = 10, filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        # Stage 1: hybrid candidate generation (lexical + dense). The MiniLM/FAISS
        # pass is skipped when the model does not use it and bge supplies the
        # dense candidates: it would cost a second encoder call per request.
        res_vec = self.tfidf.transform(resume_text)
        lex_all = self.tfidf.similarities_to_corpus(res_vec)
        mask = apply_filters(self.meta, filters).to_numpy() if filters else None
        pools = [top_k_indices(lex_all, self.candidates, mask)]
        bge_all = None
        if self._job_bge is not None:
            bge_all = self._job_bge @ self.job_vectors.encoder.encode_query(resume_text)
            pools.append(top_k_indices(bge_all, self.candidates, mask))
        use_minilm = "semantic_sim" in self.model_features or bge_all is None
        if use_minilm:
            pools.append(self.retriever.search(resume_text, self.candidates, filters)[0])
        cand = np.unique(np.concatenate(pools).astype(int))
        if len(cand) == 0:
            return []

        # Stage 2: features for every candidate in one pass.
        if use_minilm:
            q = self.retriever.embedder.encode_query(resume_text)
            sem = np.asarray([self.retriever.index.reconstruct(int(i)) for i in cand]) @ q
        else:
            sem = np.full(len(cand), np.nan)
        X = build_features(
            semantic_sims=sem,
            tfidf_sims=lex_all[cand],
            resume_skills=extract_skills_from_text(resume_text),
            job_skills=[self.meta.at[int(i), "skills"] for i in cand],
            resume_years=estimate_experience_years(resume_text),
            job_required_years=[self._job_years[int(i)] for i in cand],
            bge_sims=None if bge_all is None else bge_all[cand],
        )
        raw = self._raw(X)
        order = np.argsort(-raw, kind="stable")[:top_k]
        return build_results(self.meta, cand[order], self.calibrator(raw[order]))

    @property
    def total_indexed(self) -> int:
        return len(self.meta)
