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
