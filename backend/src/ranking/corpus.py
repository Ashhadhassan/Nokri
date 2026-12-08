"""
Job corpus preparation shared by every index builder.

The raw corpus repeats the same posting text many times under different
companies/locations (50,000 rows but only a few hundred distinct texts). We index
each distinct text once and keep a representative posting plus a count, so
results are not ten copies of the same job and embedding cost scales with
unique content instead of row count.
"""

import hashlib
import re

import pandas as pd

from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.ranking.features import required_years

META_COLUMNS = ["job_id", "title", "role", "company", "location", "experience", "skills", "required_years",
                "posting_count"]


def _content_key(title: str, description: str) -> str:
    norm = re.sub(r"\s+", " ", f"{title}||{description}".lower()).strip()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()


def job_document_text(row) -> str:
    """The one text that represents a job everywhere: TF-IDF and FAISS indexing,
    ranking features, and ``score_pair``. Built from the posting's own listed
    skills, not the extracted ones, so extraction from this text is well defined.
    """
    listed = row.get("listed_skills", row.get("skills", []))
    skills = ", ".join(str(x) for x in (list(listed) if listed is not None else []))
    exp = row.get("experience", "") or ""
    exp = f" Experience: {exp}." if exp and exp != "Not specified" else ""
    return f"{row.get('title', '')}. {row.get('role', '')}.{exp} Skills: {skills}. {row.get('description', '')}"


def prepare_corpus(jobs: pd.DataFrame) -> pd.DataFrame:
    """Deduplicate postings by content and normalise skills. Returns one row per distinct job."""
    df = jobs.copy()
    for col, default in (("role", ""), ("company", "Unknown"), ("location", "Remote"), ("experience", "")):
        if col not in df.columns:
            df[col] = default
        df[col] = df[col].fillna(default).astype(str)
    df["content_key"] = [_content_key(t, d) for t, d in zip(df["title"], df["description"])]
    counts = df.groupby("content_key").size().rename("posting_count")
    docs = df.drop_duplicates("content_key", keep="first").join(counts, on="content_key")
    # Job skills/years are extracted from exactly the text score_pair sees, so the
    # same pair gets the same features (and score) in /match and /rank. Skills are
    # canonical taxonomy names, the same vocabulary as resume skills.
    docs["listed_skills"] = docs["skills"].apply(lambda v: [str(x) for x in v] if v is not None else [])
    texts = [job_document_text(r) for r in docs.to_dict(orient="records")]
    docs["skills"] = [extract_skills_from_text(t) for t in texts]
    docs["required_years"] = [required_years(t) for t in texts]
    docs["job_id"] = docs["job_id"].astype(str)
    return docs.reset_index(drop=True)


def apply_filters(meta: pd.DataFrame, filters) -> "pd.Series":
    """Boolean mask over corpus rows for the supported metadata filters."""
    mask = pd.Series(True, index=meta.index)
    if not filters:
        return mask
    for field in ("location", "company", "title", "role"):
        value = filters.get(field)
        if value:
            mask &= meta[field].str.contains(re.escape(str(value)), case=False, na=False)
    return mask
