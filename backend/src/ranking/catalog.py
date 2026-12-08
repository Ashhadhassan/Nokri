"""
Job catalog for the job explorer (``GET /jobs`` and ``GET /jobs/{id}``).

Built from the indexed (deduplicated) corpus metadata, so it always lists the
same jobs the engines rank. Search and facets are vectorised pandas string
operations over precomputed lower-case columns, so they stay fast well beyond
the current corpus size.

Full descriptions and the posting-id -> distinct-job map come from the raw
postings file and are loaded on first use: every posting id of a collapsed
duplicate resolves to the job that represents it.
"""

import logging
import threading
from typing import Dict, List, Optional, Tuple

import pandas as pd

from backend.src.config import get_settings
from backend.src.ranking.corpus import _content_key

log = logging.getLogger(__name__)

FACET_LIMIT = 20


def _country(location: str) -> str:
    return location.rsplit(",", 1)[-1].strip() if location else ""


class JobCatalog:
    def __init__(self, meta: pd.DataFrame):
        df = meta.reset_index(drop=True).copy()
        for col, default in (("role", ""), ("company", "Unknown"), ("location", "Remote"), ("experience", "")):
            if col not in df.columns:
                df[col] = default
            df[col] = df[col].fillna(default).astype(str)
        if "posting_count" not in df.columns:
            df["posting_count"] = 1
        df["job_id"] = df["job_id"].astype(str)
        df["skills"] = df["skills"].apply(lambda v: [str(s) for s in v] if v is not None else [])
        df["country"] = df["location"].map(_country)
        self.df = df
        self._lc = {c: df[c].str.lower() for c in ("title", "role", "company", "location")}
        self._blob = (df["title"] + " | " + df["role"] + " | " + df["company"] + " | "
                      + df["skills"].map(" | ".join)).str.lower()
        self._row_by_id: Dict[str, int] = {j: i for i, j in enumerate(df["job_id"])}
        self._details: Optional[Tuple[Dict[str, int], List[Optional[str]]]] = None
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self.df)

    # --------------------------------------------------------------- search
    def search(self, q: Optional[str] = None, location: Optional[str] = None, company: Optional[str] = None,
               role: Optional[str] = None, page: int = 1, page_size: int = 20) -> dict:
        mask = pd.Series(True, index=self.df.index)
        if q and q.strip():
            for term in q.lower().split():  # every word must appear somewhere
                mask &= self._blob.str.contains(term, regex=False)
        for col, value in (("location", location), ("company", company), ("role", role)):
            if value and value.strip():
                mask &= self._lc[col].str.contains(value.strip().lower(), regex=False)
        hits = self.df[mask]
        start = (page - 1) * page_size
        facets = {
            "location": self._facet(hits["country"]),
            "company": self._facet(hits["company"]),
            "role": self._facet(hits["role"]),
        }
        return {"total": int(len(hits)), "rows": hits.iloc[start:start + page_size], "facets": facets}

    @staticmethod
    def _facet(col: pd.Series) -> List[Tuple[str, int]]:
        counts = col[col != ""].value_counts()
        # value_counts sorts by count; make ties deterministic (alphabetical)
        ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:FACET_LIMIT]
        return [(str(v), int(c)) for v, c in ordered]

    # --------------------------------------------------------------- detail
    def resolve(self, job_id: str) -> Optional[int]:
        """Row of the distinct job for any posting id (including collapsed duplicates)."""
        row = self._row_by_id.get(str(job_id))
        if row is not None:
            return row
        alias, _ = self._load_details()
        return alias.get(str(job_id))

    def description(self, row: int) -> Optional[str]:
        _, desc = self._load_details()
        return desc[row]

    def row(self, row: int) -> dict:
        return self.df.iloc[row].to_dict()

    def _load_details(self) -> Tuple[Dict[str, int], List[Optional[str]]]:
        if self._details is not None:
            return self._details
        with self._lock:
            if self._details is None:
                self._details = self._build_details()
        return self._details

    def _build_details(self) -> Tuple[Dict[str, int], List[Optional[str]]]:
        path = get_settings().jobs_path
        desc: List[Optional[str]] = [None] * len(self.df)
        if not path.exists():
            log.warning("Raw postings not found at %s: job descriptions are unavailable", path)
            return {}, desc
        raw = pd.read_parquet(path, columns=["job_id", "title", "description"])
        raw["job_id"] = raw["job_id"].astype(str)
        raw["title"] = raw["title"].fillna("").astype(str)
        raw["description"] = raw["description"].fillna("").astype(str)
        reps = raw[raw["job_id"].isin(self._row_by_id)]
        key_to_row: Dict[str, int] = {}
        for jid, title, text in zip(reps["job_id"], reps["title"], reps["description"]):
            row = self._row_by_id[jid]
            desc[row] = text
            key_to_row[_content_key(title, text)] = row
        # Same content key as a representative -> same distinct job. Keys are computed
        # once per distinct (title, description) pair, not per posting.
        pairs = raw[["title", "description"]].drop_duplicates()
        pair_row = {(t, d): key_to_row.get(_content_key(t, d))
                    for t, d in zip(pairs["title"], pairs["description"])}
        alias = {jid: pair_row[(t, d)] for jid, t, d in zip(raw["job_id"], raw["title"], raw["description"])
                 if pair_row[(t, d)] is not None}
        return alias, desc


_CATALOGS: Dict[int, Tuple[pd.DataFrame, JobCatalog]] = {}
_CATALOG_LOCK = threading.Lock()


def catalog_for(meta: pd.DataFrame) -> JobCatalog:
    """One catalog per corpus metadata frame (cached for the process)."""
    key = id(meta)
    hit = _CATALOGS.get(key)
    if hit is not None and hit[0] is meta:
        return hit[1]
    with _CATALOG_LOCK:
        hit = _CATALOGS.get(key)
        if hit is None or hit[0] is not meta:
            _CATALOGS[key] = (meta, JobCatalog(meta))
        return _CATALOGS[key][1]
