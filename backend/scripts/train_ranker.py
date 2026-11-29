"""
Trains the LightGBM LambdaRank re-ranker on human-labelled resume/job pairs
(data/raw/hf_fit_train.csv: No Fit / Potential Fit / Good Fit).

- Features come from ``pair_feature_matrix``, the same function used at serving time.
- Queries are resumes; the train/validation split holds out whole jobs, matching
  how the public test split is built (it shares resumes with train, not jobs).
- Platt scaling fitted on validation maps raw scores to 0-100 without changing the order.

Usage:  python -m backend.scripts.train_ranker
"""

import argparse
import json
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit

from backend.src.config import get_settings
from backend.src.nlp.embedder import get_embedder
from backend.src.ranking.features import FEATURE_NAMES
from backend.src.ranking.lgbm_ranker import ScoreCalibrator, pair_feature_matrix
from backend.src.ranking.tfidf_ranker import TFIDFJobRanker

LABEL_MAP = {"No Fit": 0, "Potential Fit": 1, "Good Fit": 2}


def featurize(df: pd.DataFrame, tfidf: TFIDFJobRanker):
    """Rows grouped by resume (LambdaRank needs contiguous query groups)."""
    embedder = get_embedder()
    embedder.cache_size = max(embedder.cache_size, 20000)
    X_parts, y_parts, groups = [], [], []
    for _, g in df.groupby("resume_text", sort=False):
        X_parts.append(pair_feature_matrix(g["resume_text"].iloc[0], g["job_description_text"].tolist(),
                                           embedder, tfidf))
        y_parts.append(g["target"].to_numpy())
        groups.append(len(g))
    return np.vstack(X_parts), np.concatenate(y_parts), np.asarray(groups)


def ndcg_at(y_true_groups, scores_groups, k=5):
    from backend.scripts.evaluate import ndcg_at_k

    vals = [ndcg_at_k([y for _, y in sorted(zip(s, t), key=lambda p: -p[0])], k)
            for t, s in zip(y_true_groups, scores_groups) if len(set(t)) > 1]
    return float(np.mean(vals)) if vals else float("nan")


def split_groups(arr, groups):
    out, i = [], 0
    for n in groups:
        out.append(arr[i:i + n])
        i += n
    return out


def train(train_csv: str, rounds: int = 600, seed: int = 42) -> dict:
    s = get_settings()
    t0 = time.time()
    df = pd.read_csv(train_csv)
    df["target"] = df["label"].map(LABEL_MAP)
    df = df.dropna(subset=["target", "resume_text", "job_description_text"])
    df["target"] = df["target"].astype(int)

    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=seed)
    tr_idx, va_idx = next(gss.split(df, groups=df["job_description_text"]))
    tr, va = df.iloc[tr_idx], df.iloc[va_idx]
    print(f"Pairs: train={len(tr):,} val={len(va):,} (held-out jobs: {va['job_description_text'].nunique()})")

    tfidf = TFIDFJobRanker.load()
    print("Computing features...")
    Xtr, ytr, gtr = featurize(tr, tfidf)
    Xva, yva, gva = featurize(va, tfidf)

    params = {
        "objective": "lambdarank",
        "metric": "ndcg",
        "eval_at": [5, 10],
        "learning_rate": 0.03,
        "num_leaves": 15,
        "min_data_in_leaf": 30,
        "feature_fraction": 0.9,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "lambda_l2": 1.0,
        "verbosity": -1,
        "seed": seed,
    }
    dtr = lgb.Dataset(Xtr, ytr, group=gtr, feature_name=FEATURE_NAMES)
    dva = lgb.Dataset(Xva, yva, group=gva, reference=dtr)
    booster = lgb.train(params, dtr, num_boost_round=rounds, valid_sets=[dva],
                        callbacks=[lgb.early_stopping(100, first_metric_only=True, verbose=False)])

    raw_va = booster.predict(Xva, num_iteration=booster.best_iteration)
    # Platt scaling: P(Potential or Good Fit | raw score), strictly monotone.
    platt = LogisticRegression(C=1e6).fit(raw_va.reshape(-1, 1), (yva >= 1).astype(int))
    calibrator = ScoreCalibrator(platt.coef_[0][0], platt.intercept_[0])

    booster.save_model(str(s.lgbm_path), num_iteration=booster.best_iteration)
    calibrator.to_json(s.lgbm_calibration_path)

    yg, sg = split_groups(yva, gva), split_groups(raw_va, gva)
    baseline = split_groups(Xva[:, FEATURE_NAMES.index("tfidf_sim")], gva)
    report = {
        "best_iteration": booster.best_iteration,
        "val_ndcg@5": ndcg_at(yg, sg, 5),
        "val_ndcg@5_tfidf_feature_only": ndcg_at(yg, baseline, 5),
        "feature_importance_gain": dict(zip(FEATURE_NAMES, map(float, booster.feature_importance("gain")))),
        "seconds": round(time.time() - t0, 1),
    }
    print(json.dumps(report, indent=2))
    print(f"Saved {s.lgbm_path} and {s.lgbm_calibration_path}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-csv", default=str(get_settings().data_dir / "raw" / "hf_fit_train.csv"))
    ap.add_argument("--rounds", type=int, default=600)
    a = ap.parse_args()
    train(a.train_csv, a.rounds)
