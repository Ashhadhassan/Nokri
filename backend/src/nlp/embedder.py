"""
Sentence-embedding wrapper with lazy model loading and an LRU cache for queries.

The same resume is typically scored many times in a session (switching
engines/tabs, Match then Rank), and encoding is the dominant CPU cost, so
query embeddings are cached by text hash.

Two interchangeable backends produce the same normalised MiniLM embeddings:

* ``torch`` (default): sentence-transformers on PyTorch.
* ``onnx``: onnxruntime + the ``tokenizers`` library on a graph exported by
  ``python -m backend.scripts.export_onnx`` (fp32, or int8 with
  ``MATCHER_EMBEDDING_ONNX_QUANTIZED=true``). Needs neither torch nor
  sentence-transformers at serving time.

Select with ``MATCHER_EMBEDDING_BACKEND=torch|onnx``.
"""

import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np

from backend.src.config import PROJECT_ROOT, MissingArtifactError, get_settings

BACKENDS = ("torch", "onnx")
ONNX_FP32 = "model.onnx"
ONNX_INT8 = "model.int8.onnx"
ONNX_TOKENIZER = "tokenizer.json"
ONNX_INFO = "export_info.json"


def onnx_dir() -> Path:
    """Where the exported ONNX model lives (``MATCHER_EMBEDDING_ONNX_DIR``, default ``models/onnx``)."""
    s = get_settings()
    p = Path(s.embedding_onnx_dir) if s.embedding_onnx_dir else Path(s.models_dir) / "onnx"
    return p if p.is_absolute() else PROJECT_ROOT / p


def _dimension(st_model) -> int:
    """Embedding size; the method was renamed in sentence-transformers 6."""
    fn = getattr(st_model, "get_embedding_dimension", None) or st_model.get_sentence_embedding_dimension
    return fn()


class _TorchBackend:
    def __init__(self, model_name: str, max_tokens: int, num_threads: int):
        if num_threads > 0:
            import torch

            torch.set_num_threads(num_threads)
        from sentence_transformers import SentenceTransformer

        m = SentenceTransformer(model_name, device="cpu")
        m.max_seq_length = max_tokens
        self.model = m
        self.dimension = int(_dimension(m))

    def encode(self, texts: List[str], batch_size: int) -> np.ndarray:
        return self.model.encode(texts, batch_size=batch_size, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True)


class _OnnxBackend:
    """onnxruntime session over the exported graph, whose output is already pooled and normalised."""

    def __init__(self, model_name: str, max_tokens: int, num_threads: int, directory: Path, quantized: bool):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path = directory / (ONNX_INT8 if quantized else ONNX_FP32)
        for p in (model_path, directory / ONNX_TOKENIZER, directory / ONNX_INFO):
            if not p.exists():
                raise MissingArtifactError(p, reason="not found (export it with: python -m backend.scripts.export_onnx)")
        info = json.loads((directory / ONNX_INFO).read_text())
        if info.get("model_name") != model_name:
            raise MissingArtifactError(model_path, reason=f"was exported from {info.get('model_name')!r}, "
                                                          f"not {model_name!r}")
        tok = Tokenizer.from_file(str(directory / ONNX_TOKENIZER))
        tok.enable_truncation(max_length=max_tokens)
        tok.no_padding()
        self.tokenizer = tok
        self.dimension = int(info["dimension"])

        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        # The CPU arena keeps the peak of the largest batch forever (+1.3 GB after one 64 x 256-token
        # batch); without it memory returns to baseline for ~10% single-text latency.
        opts.enable_cpu_mem_arena = False
        if num_threads > 0:
            opts.intra_op_num_threads = num_threads
            opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self.session.get_inputs()}
        self.path = model_path
        # Dynamic int8 quantises activations with one scale per batch, so a text's vector would depend on
        # which texts share its batch. One text per run keeps it deterministic and costs nothing on 1-2
        # threads (batching only amortises per-call overhead, which is small next to 256-token inputs).
        self.max_batch = 1 if quantized else None

    def encode(self, texts: List[str], batch_size: int) -> np.ndarray:
        encs = self.tokenizer.encode_batch(texts)
        batch_size = min(batch_size, self.max_batch or batch_size)
        out = np.empty((len(texts), self.dimension), dtype=np.float32)
        # Batch by similar length so short texts are not padded to the longest one.
        order = np.argsort([len(e.ids) for e in encs], kind="stable")
        for start in range(0, len(order), batch_size):
            chunk = order[start:start + batch_size]
            width = max(len(encs[i].ids) for i in chunk)
            ids = np.zeros((len(chunk), width), dtype=np.int64)
            mask = np.zeros((len(chunk), width), dtype=np.int64)
            types = np.zeros((len(chunk), width), dtype=np.int64)
            for row, i in enumerate(chunk):
                n = len(encs[i].ids)
                ids[row, :n] = encs[i].ids
                mask[row, :n] = 1
                types[row, :n] = encs[i].type_ids
            feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": types}
            out[chunk] = self.session.run(None, {k: v for k, v in feed.items() if k in self._inputs})[0]
        return out


class Embedder:
    def __init__(self, model_name: Optional[str] = None, cache_size: Optional[int] = None,
                 max_tokens: Optional[int] = None, backend: Optional[str] = None,
                 onnx_quantized: Optional[bool] = None, num_threads: Optional[int] = None,
                 onnx_path: Optional[Path] = None):
        s = get_settings()
        self.model_name = model_name or s.embedding_model
        self.cache_size = cache_size if cache_size is not None else s.embedding_cache_size
        self.max_tokens = max_tokens or s.embedding_max_tokens
        self.backend = (backend or s.embedding_backend).lower()
        if self.backend not in BACKENDS:
            raise ValueError(f"Unknown embedding backend {self.backend!r}; expected one of {BACKENDS}.")
        self.onnx_quantized = (onnx_quantized if onnx_quantized is not None
                               else s.embedding_onnx_quantized)
        self.num_threads = num_threads if num_threads is not None else s.embedding_num_threads
        self.onnx_path = Path(onnx_path) if onnx_path else None
        self._model = None
        self._load_lock = threading.Lock()
        self._cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self.cache_hits = 0
        self.cache_misses = 0

    @property
    def model(self):
        """The loaded backend (``_TorchBackend`` or ``_OnnxBackend``)."""
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    if self.backend == "onnx":
                        self._model = _OnnxBackend(self.model_name, self.max_tokens, self.num_threads,
                                                   self.onnx_path or onnx_dir(), self.onnx_quantized)
                    else:
                        self._model = _TorchBackend(self.model_name, self.max_tokens, self.num_threads)
        return self._model

    @property
    def dimension(self) -> int:
        return int(self.model.dimension)

    def encode(self, texts: Sequence[str], batch_size: int = 64) -> np.ndarray:
        texts = list(texts)
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        return np.ascontiguousarray(self.model.encode(texts, batch_size), dtype=np.float32)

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
