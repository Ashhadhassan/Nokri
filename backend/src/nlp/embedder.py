"""
Sentence-embedding wrapper with lazy model loading and an LRU cache for queries.

The same resume is typically scored many times in a session (switching
engines/tabs, Match then Rank), and encoding is the dominant CPU cost, so
query embeddings are cached by text hash.
"""

import hashlib
import threading
from collections import OrderedDict
from typing import List, Optional, Sequence

import numpy as np

from backend.src.config import get_settings


class Embedder:
    def __init__(self, model_name: Optional[str] = None, cache_size: Optional[int] = None,
                 max_tokens: Optional[int] = None):
        s = get_settings()
        self.model_name = model_name or s.embedding_model
        self.cache_size = cache_size if cache_size is not None else s.embedding_cache_size
        self.max_tokens = max_tokens or s.embedding_max_tokens
        self._model = None
        self._load_lock = threading.Lock()
        self._cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self.cache_hits = 0
        self.cache_misses = 0

    @property
    def model(self):
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    m = SentenceTransformer(self.model_name, device="cpu")
                    m.max_seq_length = self.max_tokens
                    self._model = m
        return self._model

    @property
    def dimension(self) -> int:
        return int(self.model.get_sentence_embedding_dimension())

    def encode(self, texts: Sequence[str], batch_size: int = 64) -> np.ndarray:
        vecs = self.model.encode(list(texts), batch_size=batch_size, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True)
        return np.ascontiguousarray(vecs, dtype=np.float32)

    def encode_query(self, text: str) -> np.ndarray:
        """Normalised embedding of one text, cached."""
        key = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
        with self._cache_lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                self.cache_hits += 1
                return hit
        vec = self.encode([text])[0]
        with self._cache_lock:
            self.cache_misses += 1
            self._cache[key] = vec
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return vec

    def encode_many_cached(self, texts: List[str]) -> np.ndarray:
        return np.vstack([self.encode_query(t) for t in texts]) if texts else np.zeros((0, 0), np.float32)


_default: Optional[Embedder] = None
_default_lock = threading.Lock()


def get_embedder() -> Embedder:
    global _default
    if _default is None:
        with _default_lock:
            if _default is None:
                _default = Embedder()
    return _default
