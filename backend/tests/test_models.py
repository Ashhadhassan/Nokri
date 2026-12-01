"""Dense retriever and two-stage re-ranker tests (need the MiniLM model; downloaded on first run)."""

import numpy as np
import pandas as pd
import pytest

from backend.src.config import get_settings
from backend.src.ranking.corpus import job_document_text
from backend.tests.conftest import RESUME

pytestmark = pytest.mark.slow


def test_faiss_rank(dense):
    ranked = dense.rank_jobs(RESUME, top_k=3)
    assert len(ranked) == 3
    assert all(0 <= r["score"] <= 100 for r in ranked)
    assert ranked[0]["score"] >= ranked[-1]["score"]


def test_faiss_filtered_search_is_exact(dense, small_corpus):
    loc = small_corpus["location"].value_counts().index[0].split(",")[0]
    ranked = dense.rank_jobs(RESUME, top_k=3, filters={"location": loc})
    assert len(ranked) == 3 and all(loc.lower() in r["location"].lower() for r in ranked)
    assert dense.rank_jobs(RESUME, top_k=3, filters={"location": "zz-no-such-place"}) == []


def test_faiss_save_load(dense, tmp_path):
    from backend.src.ranking.faiss_retriever import FAISSDenseRetriever

    dense.save(tmp_path / "i.bin", tmp_path / "m.parquet")
    loaded = FAISSDenseRetriever.load(tmp_path / "i.bin", tmp_path / "m.parquet", embedder=dense.embedder)
    assert [r["job_id"] for r in loaded.rank_jobs(RESUME, 3)] == [r["job_id"] for r in dense.rank_jobs(RESUME, 3)]


def test_query_embedding_cache(dense):
    e = dense.embedder
    before = e.cache_hits
    dense.rank_jobs("unique query text for cache test", 1)
    dense.rank_jobs("unique query text for cache test", 1)
    assert e.cache_hits == before + 1


@pytest.fixture(scope="module")
def lgbm(dense, tfidf):
    s = get_settings()
    if not (s.lgbm_path.exists() and s.lgbm_calibration_path.exists()):
        pytest.skip("trained re-ranker not present")
    from backend.src.ranking.lgbm_ranker import TwoStageLGBMRanker

    return TwoStageLGBMRanker.load(dense, tfidf)


def test_lgbm_rank_and_range(lgbm):
    ranked = lgbm.rank_jobs(RESUME, top_k=5)
    assert len(ranked) == 5
    assert all(0 <= r["score"] <= 100 for r in ranked)
    assert all(a["score"] >= b["score"] for a, b in zip(ranked, ranked[1:]))


def test_lgbm_pair_score_matches_rank_score(lgbm, small_corpus):
    """The same resume/job pair must score the same in /match and /rank."""
    top = lgbm.rank_jobs(RESUME, top_k=3)
    by_id = small_corpus.set_index("job_id")
    for r in top:
        text = job_document_text(by_id.loc[r["job_id"]].to_dict())
        assert lgbm.score_pair(RESUME, text) == pytest.approx(r["score"], abs=1.0)


def test_lgbm_calibration_monotone(lgbm):
    raw = np.linspace(-5, 5, 50)
    out = lgbm.calibrator(raw)
    assert np.all(np.diff(out) >= 0) and out.min() >= 0 and out.max() <= 100


def test_lgbm_rejects_mismatched_corpora(dense, tfidf, small_corpus):
    from backend.src.ranking.lgbm_ranker import TwoStageLGBMRanker
    from backend.src.ranking.tfidf_ranker import TFIDFJobRanker

    other = TFIDFJobRanker().fit(pd.concat([small_corpus.iloc[1:], small_corpus.iloc[:1]]))
    with pytest.raises(ValueError):
        TwoStageLGBMRanker.load(dense, other)


def test_lgbm_uses_known_features(lgbm):
    from backend.src.ranking.features import FEATURE_NAMES

    assert lgbm.model_features and set(lgbm.model_features) <= set(FEATURE_NAMES)


def test_load_booster_tolerates_crlf(tmp_path):
    """A Windows checkout with core.autocrlf=true rewrites the model file with CRLF."""
    import lightgbm as lgb

    from backend.src.ranking.lgbm_ranker import load_booster

    rng = np.random.default_rng(0)
    X, y = rng.random((60, 2)), rng.integers(0, 3, 60)
    b = lgb.train({"objective": "lambdarank", "verbosity": -1, "min_data_in_leaf": 5},
                  lgb.Dataset(X, y, group=[6] * 10), num_boost_round=3)
    path = tmp_path / "m.txt"
    path.write_bytes(b.model_to_string().replace("\n", "\r\n").encode())
    assert np.allclose(load_booster(path).predict(X), b.predict(X))


class _FakeEncoder:
    model_name = "fake-encoder"
    dimension = 3

    def __init__(self):
        self.encoded = 0

    def _vec(self, t):
        v = np.array([len(t), t.count("a") + 1, 1.0], np.float32)
        return v / np.linalg.norm(v)

    def encode(self, texts, batch_size=16):
        self.encoded += len(texts)
        return np.vstack([self._vec(t) for t in texts])

    def encode_many_cached(self, texts):
        return self.encode(texts)


def test_job_vector_store_persists_by_text(tmp_path):
    from backend.src.ranking.rerank_encoder import JobVectorStore

    enc = _FakeEncoder()
    store = JobVectorStore(enc, tmp_path / "v.npz")
    store.add(["job a", "job bb", "job a"])
    assert enc.encoded == 2

    enc2 = _FakeEncoder()
    reloaded = JobVectorStore(enc2, tmp_path / "v.npz")
    got = reloaded.get(["job bb", "unseen job", "job a"])
    assert enc2.encoded == 1  # only the unseen text is encoded
    assert np.allclose(got[0], store.get(["job bb"])[0]) and got.shape == (3, 3)
    assert "unseen job" not in reloaded  # ad-hoc texts are not stored

    other = _FakeEncoder()
    other.model_name = "another-model"
    assert "job a" not in JobVectorStore(other, tmp_path / "v.npz")  # vectors of another model are ignored


def test_job_clustered_ci_brackets_a_consistent_win():
    from backend.scripts.evaluate import job_clustered_diff_ci

    rng = np.random.default_rng(0)
    jobs = [f"job {i}" for i in range(30)]
    queries, good, bad = [], [], []
    for _ in range(40):
        js = list(rng.choice(jobs, 6, replace=False))
        labels = [0, 0, 1, 1, 2, 2]
        queries.append({"jobs": js, "labels": labels})
        good.append(np.array(labels, float))   # perfect ordering
        bad.append(-np.array(labels, float))   # reversed ordering
    lo, hi = job_clustered_diff_ci(queries, good, bad, n=50)
    assert 0 < lo <= hi
    lo, hi = job_clustered_diff_ci(queries, good, good, n=20)
    assert lo == hi == 0
