"""
Shared fixtures. Model tests build tiny artifacts from the committed corpus, so
they always run (they no longer pass vacuously when models/ is empty).
"""

import io

import pandas as pd
import pytest

from backend.src.config import get_settings
from backend.src.ranking.corpus import prepare_corpus


@pytest.fixture(scope="session")
def small_corpus() -> pd.DataFrame:
    raw = pd.read_parquet(get_settings().jobs_path)
    return prepare_corpus(raw.head(4000))


@pytest.fixture(scope="session")
def tfidf(small_corpus):
    from backend.src.ranking.tfidf_ranker import TFIDFJobRanker

    return TFIDFJobRanker().fit(small_corpus)


@pytest.fixture(scope="session")
def dense(small_corpus):
    pytest.importorskip("sentence_transformers")
    from backend.src.ranking.faiss_retriever import FAISSDenseRetriever

    return FAISSDenseRetriever().fit(small_corpus)


@pytest.fixture
def docx_bytes() -> bytes:
    import docx

    d = docx.Document()
    d.add_paragraph("Data engineer with 6 years of experience.")
    d.add_paragraph("Skills: Python, SQL, Docker, Apache Spark")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


RESUME = (
    "Senior software engineer with 6 years of experience building REST APIs in Python and Django, "
    "deploying with Docker and Kubernetes on Amazon Web Services, and tuning PostgreSQL."
)
