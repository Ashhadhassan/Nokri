"""
Second sentence encoder, used only for re-ranking features.

The retrieval embedder (``settings.embedding_model``, MiniLM-L6 at 256 tokens)
is tuned for speed. Of the pair scorers we measured with job-grouped CV on the
HF train split, BAAI/bge-small-en-v1.5 was the only one above TF-IDF (NDCG@5
+0.011 on its own; MiniLM, e5-small and an ms-marco cross-encoder were at or
below TF-IDF). 256 tokens scored as well as 512 in CV at about half the CPU
cost (12 layers vs MiniLM-L6's 6), so that is the default.

Job vectors for the indexed corpus are computed once and kept in
``models/lgbm_job_vectors.npz`` keyed by text hash, so ``rank_jobs`` and
``score_pairs`` use the very same vector for the same job text.

Override with ``MATCHER_RERANK_ENCODER`` / ``MATCHER_RERANK_MAX_TOKENS`` (the
re-ranker must then be retrained).
"""

import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Dict, Optional, Sequence

import numpy as np

from backend.src.config import get_settings
from backend.src.nlp.embedder import Embedder

log = logging.getLogger(__name__)

RERANK_ENCODER = os.environ.get("MATCHER_RERANK_ENCODER", "BAAI/bge-small-en-v1.5")
RERANK_MAX_TOKENS = int(os.environ.get("MATCHER_RERANK_MAX_TOKENS", "256"))

_default: Optional[Embedder] = None
_lock = threading.Lock()


def get_rerank_encoder() -> Embedder:
    global _default
    if _default is None:
        with _lock:
            if _default is None:
                _default = Embedder(model_name=RERANK_ENCODER, max_tokens=RERANK_MAX_TOKENS)
    return _default


def text_key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()


def job_vectors_path() -> Path:
    return get_settings().lgbm_path.with_name("lgbm_job_vectors.npz")


class JobVectorStore:
    """Hash-keyed job vectors for one encoder.

    With ``persist`` (the default) they are stored next to the re-ranker, so the
    indexed corpus is encoded once, not at every start-up.
    """

    def __init__(self, encoder: Embedder, path: Optional[Path] = None, persist: bool = True):
        self.encoder = encoder
        # Vectors depend on the model and on where it truncates.
        self.model_id = f"{encoder.model_name}@{getattr(encoder, 'max_tokens', '')}"
        self.persist = persist
        self.path = Path(path or job_vectors_path())
        self._vecs: Dict[str, np.ndarray] = {}
        if persist:
            self._load()

    def __contains__(self, text: str) -> bool:
        return text_key(text) in self._vecs

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            blob = np.load(self.path, allow_pickle=False)
            if str(blob["model"]) != self.model_id:
                return
            self._vecs = dict(zip(blob["keys"].tolist(), blob["vectors"]))
        except Exception as e:  # a corrupt cache is rebuilt, never fatal
            log.warning("Ignoring unreadable job-vector cache %s: %s", self.path, e)

    def _save(self) -> None:
        keys = sorted(self._vecs)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp.npz")
            np.savez(tmp, model=np.array(self.model_id), keys=np.array(keys),
                     vectors=np.vstack([self._vecs[k] for k in keys]))
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("Could not write job-vector cache %s: %s", self.path, e)

    def add(self, texts: Sequence[str]) -> None:
        """Encode and store any of ``texts`` not stored yet (e.g. the indexed corpus)."""
        missing = list(dict.fromkeys(t for t in texts if text_key(t) not in self._vecs))
        if not missing:
            return
        log.info("Encoding %d job texts with %s", len(missing), self.encoder.model_name)
        for t, v in zip(missing, self.encoder.encode(missing, batch_size=16)):
            self._vecs[text_key(t)] = v
        if self.persist:
            self._save()

    def get(self, texts: Sequence[str]) -> np.ndarray:
        """Vectors for ``texts``. Unknown texts go through the encoder's LRU cache and are not stored."""
        texts = list(texts)
        if not texts:
            return np.zeros((0, self.encoder.dimension), np.float32)
        out = [self._vecs.get(text_key(t)) for t in texts]
        missing = [t for t, v in zip(texts, out) if v is None]
        if missing:
            it = iter(self.encoder.encode_many_cached(missing))
            out = [v if v is not None else next(it) for v in out]
        return np.vstack(out)
