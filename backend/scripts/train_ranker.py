"""
Trains the LightGBM LambdaRank re-ranker on human-labelled resume/job pairs
(data/raw/hf_fit_train.csv: No Fit / Potential Fit / Good Fit).

- Features come from ``pair_feature_matrix``, the same function used at serving time.
- Model selection uses K-fold cross-validation grouped by job, repeated over
  several seeds: the public test split shares resumes with train but no jobs, so
  every validation fold holds out whole jobs. The metric is NDCG@5 over resumes
  with >= 3 jobs and >= 2 distinct labels, exactly as in ``evaluate``.
  A single 80/20 job split was used before; it reported a +0.027 gain that the
  test split did not confirm, and under CV that model is below TF-IDF.
- Baselines in the same folds: TF-IDF alone, the re-rank encoder alone, and a
  logistic-regression blend. Among GBM configs within ``SELECTION_TOLERANCE``
  of the best mean CV NDCG@5 (well inside the seed-to-seed spread), the
  simplest one (fewest features, then leaves, then rounds) is refitted on all
  training pairs. Platt scaling is fitted on its out-of-fold
  scores, so calibration never sees a pair the model was trained on.
- ``hf_fit_test.csv`` is never read here.

Usage:  python -m backend.scripts.train_ranker [--seeds 3] [--folds 5]
"""

import argparse
import itertools
import json
import time
from typing import Callable, Dict, List

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.src.config import get_settings
from backend.src.nlp.embedder import get_embedder
from backend.src.ranking.features import FEATURE_NAMES
from backend.src.ranking.lgbm_ranker import ScoreCalibrator, pair_feature_matrix
from backend.src.ranking.rerank_encoder import JobVectorStore, get_rerank_encoder
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker

LABEL_MAP = {"No Fit": 0, "Potential Fit": 1, "Good Fit": 2}

# Candidate feature sets. Skill/experience counts were dropped after ablation:
# alone they score NDCG@5 0.53-0.73 in CV (TF-IDF 0.77, random 0.70) and, mixed
# in, they let the GBM fit job-level quirks of the ~220 training jobs per fold
# (the 8-feature model is below TF-IDF in CV). Skill coverage stays a candidate.
FEATURE_SETS: Dict[str, List[str]] = {
    "tfidf+bge": ["tfidf_sim", "bge_sim"],
    "tfidf+minilm+bge": ["tfidf_sim", "semantic_sim", "bge_sim"],
    "tfidf+bge+coverage": ["tfidf_sim", "bge_sim", "skill_coverage"],
}
GRID = {"num_leaves": [3, 7], "min_data_in_leaf": [50, 150], "num_boost_round": [100, 300]}
# CV differences below this are noise (seed std of CV NDCG@5 is ~0.008).
SELECTION_TOLERANCE = 0.002
BASE_PARAMS = {
    "objective": "lambdarank",
    "learning_rate": 0.03,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "verbosity": -1,
}


# ------------------------------------------------------------------ data
def load_pairs(train_csv: str) -> pd.DataFrame:
    df = pd.read_csv(train_csv)
    df["target"] = df["label"].map(LABEL_MAP)
    df = df.dropna(subset=["target", "resume_text", "job_description_text"]).copy()
    df["target"] = df["target"].astype(int)
    df["qid"] = df["resume_text"].factorize()[0]
    df["jid"] = df["job_description_text"].factorize()[0]
    # LambdaRank needs each query's rows to be contiguous.
    return df.sort_values("qid", kind="stable").reset_index(drop=True)


def featurize(df: pd.DataFrame, tfidf: TFIDFJobRanker) -> np.ndarray:
    embedder = get_embedder()
    embedder.cache_size = max(embedder.cache_size, 20000)
    vectors = JobVectorStore(get_rerank_encoder(), persist=False)
    vectors.add(df["job_description_text"].unique().tolist())
    X = np.zeros((len(df), len(FEATURE_NAMES)), np.float32)
    for _, g in df.groupby("qid", sort=False):
        X[g.index] = pair_feature_matrix(g["resume_text"].iloc[0], g["job_description_text"].tolist(),
                                         embedder, tfidf, vectors)
    return X


# --------------------------------------------------------------- metrics
def query_ndcg5(qid: np.ndarray, y: np.ndarray, s: np.ndarray) -> Dict[int, float]:
    """Per-resume NDCG@5 with the benchmark's query filter (>= 3 jobs, >= 2 labels)."""
    from backend.scripts.evaluate import ndcg_at_k, ranked_labels

    out = {}
    for q in np.unique(qid):
        m = qid == q
        if m.sum() >= 3 and len(np.unique(y[m])) >= 2:
            out[int(q)] = ndcg_at_k(ranked_labels(s[m], y[m]), 5)
    return out


def job_folds(jid: np.ndarray, n_folds: int, seed: int) -> np.ndarray:
    jobs = np.unique(jid)
    np.random.default_rng(seed).shuffle(jobs)
    fold_of = {j: i % n_folds for i, j in enumerate(jobs)}
    return np.array([fold_of[j] for j in jid])


Scorer = Callable[[np.ndarray, np.ndarray, np.ndarray, np.ndarray], np.ndarray]


def cross_validate(df, X, scorer: Scorer, seeds, n_folds):
    """Mean CV NDCG@5 (per-resume values averaged within seed, then over seeds) and seed-0 OOF scores."""
    qid, jid, y = df["qid"].to_numpy(), df["jid"].to_numpy(), df["target"].to_numpy()
    per_seed, oof = [], np.full(len(df), np.nan)
    for seed in seeds:
        folds = job_folds(jid, n_folds, seed)
        vals = []
        for k in range(n_folds):
            tr, va = folds != k, folds == k
            s = scorer(X[tr], y[tr], qid[tr], X[va])
            if seed == seeds[0]:
                oof[va] = s
            vals += list(query_ndcg5(qid[va], y[va], s).values())
        per_seed.append(float(np.mean(vals)))
    return float(np.mean(per_seed)), float(np.std(per_seed)), oof


def col(name):
    return FEATURE_NAMES.index(name)


def single_feature(name: str) -> Scorer:
    return lambda Xtr, ytr, qtr, Xva: Xva[:, col(name)]


def logistic_blend(cols: List[str]) -> Scorer:
    idx = [col(c) for c in cols]

    def fit_predict(Xtr, ytr, qtr, Xva):
        med = np.nanmedian(Xtr[:, idx], axis=0)
        a, b = np.where(np.isnan(Xtr[:, idx]), med, Xtr[:, idx]), np.where(np.isnan(Xva[:, idx]), med, Xva[:, idx])
        s = 0.0
        for thr in (1, 2):  # ordinal: P(>= Potential) + P(Good)
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000)).fit(a, (ytr >= thr).astype(int))
            s = s + m.decision_function(b)
        return s
    return fit_predict


def gbm_params(cols: List[str], cfg: dict, seed: int = 42) -> dict:
    p = dict(BASE_PARAMS, seed=seed, num_leaves=cfg["num_leaves"], min_data_in_leaf=cfg["min_data_in_leaf"])
    if cfg.get("monotone", True):
        p["monotone_constraints"] = [1] * len(cols)  # more similar / more covered never ranks lower
    return p


def fit_gbm(Xtr, ytr, qtr, cols, cfg) -> lgb.Booster:
    groups = np.diff(np.flatnonzero(np.r_[True, qtr[1:] != qtr[:-1], True]))
    ds = lgb.Dataset(Xtr[:, [col(c) for c in cols]], ytr, group=groups, feature_name=cols)
    return lgb.train(gbm_params(cols, cfg), ds, num_boost_round=cfg["num_boost_round"])


def gbm_scorer(cols, cfg) -> Scorer:
    return lambda Xtr, ytr, qtr, Xva: fit_gbm(Xtr, ytr, qtr, cols, cfg).predict(Xva[:, [col(c) for c in cols]])


# ------------------------------------------------------------------ main
def train(train_csv: str, seeds=(0, 1, 2), n_folds: int = 5) -> dict:
    s = get_settings()
    t0 = time.time()
    df = load_pairs(train_csv)
    print(f"Pairs: {len(df):,}  resumes: {df['qid'].nunique()}  jobs: {df['jid'].nunique()}")
    print("Computing features...")
    X = featurize(df, TFIDFJobRanker.load())
    print(f"  done in {time.time() - t0:.0f}s")

    cv = {}

    def run(name, scorer):
        m, sd, oof = cross_validate(df, X, scorer, list(seeds), n_folds)
        cv[name] = {"ndcg@5": round(m, 4), "seed_std": round(sd, 4)}
        print(f"  {name:55s} {m:.4f} (+/- {sd:.4f} over seeds)")
        return m, oof

    print(f"Job-grouped {n_folds}-fold CV x {len(seeds)} seeds, NDCG@5:")
    run("baseline: tfidf_sim", single_feature("tfidf_sim"))
    run("baseline: semantic_sim (MiniLM)", single_feature("semantic_sim"))
    run("baseline: bge_sim", single_feature("bge_sim"))
    run("baseline: logistic tfidf+bge", logistic_blend(["tfidf_sim", "bge_sim"]))
    run("legacy: 8 features, 15 leaves, 300 rounds", gbm_scorer(FEATURE_NAMES[:8], {
        "num_leaves": 15, "min_data_in_leaf": 30, "num_boost_round": 300, "monotone": False}))

    tried = []
    for fs_name, cols in FEATURE_SETS.items():
        for values in itertools.product(*GRID.values()):
            cfg = dict(zip(GRID, values))
            name = f"gbm {fs_name} L{cfg['num_leaves']} m{cfg['min_data_in_leaf']} r{cfg['num_boost_round']}"
            m, oof = run(name, gbm_scorer(cols, cfg))
            tried.append((m, name, cols, cfg, oof))

    top = max(t[0] for t in tried)
    near = [t for t in tried if t[0] >= top - SELECTION_TOLERANCE]
    m, name, cols, cfg, oof = min(near, key=lambda t: (len(t[2]), t[3]["num_leaves"], t[3]["num_boost_round"],
                                                       -t[0]))
    print(f"Selected: {name} (CV NDCG@5 {m:.4f}; best {top:.4f}, tolerance {SELECTION_TOLERANCE})")
    booster = fit_gbm(X, df["target"].to_numpy(), df["qid"].to_numpy(), cols, cfg)
    # Platt scaling on out-of-fold scores: P(Potential or Good Fit | raw score), strictly monotone.
    platt = LogisticRegression(C=1e6).fit(oof.reshape(-1, 1), (df["target"].to_numpy() >= 1).astype(int))
    calibrator = ScoreCalibrator(platt.coef_[0][0], platt.intercept_[0])

    booster.save_model(str(s.lgbm_path))
    calibrator.to_json(s.lgbm_calibration_path)
    enc = get_rerank_encoder()
    report = {
        "selected": name,
        "selection_rule": f"simplest config within {SELECTION_TOLERANCE} of the best CV NDCG@5 ({top:.4f})",
        "rerank_encoder": f"{enc.model_name}@{enc.max_tokens}",
        "features": cols,
        "params": {**gbm_params(cols, cfg), "num_boost_round": cfg["num_boost_round"]},
        "cv": {"folds": n_folds, "seeds": list(seeds), "grouped_by": "job", "metric": "ndcg@5", "results": cv},
        "feature_importance_gain": dict(zip(cols, map(float, booster.feature_importance("gain")))),
        "seconds": round(time.time() - t0, 1),
    }
    # Training provenance travels with the calibration file (read by evaluate's report).
    cal = json.loads(s.lgbm_calibration_path.read_text())
    s.lgbm_calibration_path.write_text(json.dumps({**cal, "training": report}, indent=2))
    print(json.dumps({k: report[k] for k in ("selected", "features", "feature_importance_gain")}, indent=2))
    print(f"Saved {s.lgbm_path} and {s.lgbm_calibration_path} in {report['seconds']}s")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-csv", default=str(get_settings().data_dir / "raw" / "hf_fit_train.csv"))
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--folds", type=int, default=5)
    a = ap.parse_args()
    train(a.train_csv, tuple(range(a.seeds)), a.folds)
