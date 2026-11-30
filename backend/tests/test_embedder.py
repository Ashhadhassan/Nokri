"""Embedder backend tests: settings selection, cache behaviour, and ONNX/torch agreement."""

import numpy as np
import pytest

from backend.src.config import MissingArtifactError, get_settings
from backend.src.nlp import embedder as emb_mod
from backend.src.nlp.embedder import ONNX_FP32, ONNX_INFO, ONNX_INT8, ONNX_TOKENIZER, Embedder, onnx_dir
from backend.tests.conftest import RESUME

TEXTS = [
    RESUME,
    "Registered nurse with ICU experience and patient care skills.",
    "Marketing manager: SEO, content strategy, Google Analytics.",
    "Short.",
    "Accountant " * 400,  # longer than the 256-token limit, must be truncated identically
]


class _FakeBackend:
    dimension = 3

    def __init__(self):
        self.calls = 0

    def encode(self, texts, batch_size):
        self.calls += 1
        v = np.array([[len(t), 1.0, 0.0] for t in texts], dtype=np.float64)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


def test_backend_from_settings(monkeypatch):
    monkeypatch.setenv("MATCHER_EMBEDDING_BACKEND", "onnx")
    monkeypatch.setenv("MATCHER_EMBEDDING_ONNX_QUANTIZED", "true")
    monkeypatch.setenv("MATCHER_EMBEDDING_NUM_THREADS", "1")
    get_settings.cache_clear()
    try:
        e = Embedder()
        assert (e.backend, e.onnx_quantized, e.num_threads) == ("onnx", True, 1)
        assert Embedder(backend="torch").backend == "torch"
    finally:
        get_settings.cache_clear()


def test_unknown_backend_rejected():
    with pytest.raises(ValueError):
        Embedder(backend="tensorflow")


def test_cache_and_dtype_with_fake_backend():
    e = Embedder(backend="torch", cache_size=2)
    fake = _FakeBackend()
    e._model = fake
    a = e.encode_query("abc")
    assert a.dtype == np.float32 and a.shape == (3,)
    e.encode_query("abc")
    assert (e.cache_hits, e.cache_misses, fake.calls) == (1, 1, 1)
    e.encode_query("d")
    e.encode_query("ef")  # evicts "abc"
    e.encode_query("abc")
    assert e.cache_misses == 4
    assert e.encode([]).shape == (0, 3)
    assert e.encode_many_cached(["d", "ef"]).shape == (2, 3)


def test_onnx_missing_export_raises(tmp_path):
    e = Embedder(backend="onnx", onnx_path=tmp_path)
    with pytest.raises(MissingArtifactError, match="export_onnx"):
        _ = e.model


def test_onnx_dir_follows_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("MATCHER_EMBEDDING_ONNX_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        assert emb_mod.onnx_dir() == tmp_path
        monkeypatch.delenv("MATCHER_EMBEDDING_ONNX_DIR")
        get_settings.cache_clear()
        assert onnx_dir() == get_settings().models_dir / "onnx"
    finally:
        get_settings.cache_clear()


def _onnx_export_present() -> bool:
    d = onnx_dir()
    return all((d / f).exists() for f in (ONNX_FP32, ONNX_INT8, ONNX_TOKENIZER, ONNX_INFO))


onnx_required = pytest.mark.skipif(not _onnx_export_present(),
                                   reason="ONNX export not present (python -m backend.scripts.export_onnx)")


@pytest.fixture(scope="module")
def torch_vecs():
    pytest.importorskip("sentence_transformers")
    return Embedder(backend="torch").encode(TEXTS)


@pytest.mark.slow
@onnx_required
@pytest.mark.parametrize("quantized, min_cos", [(False, 0.9999), (True, 0.97)])
def test_onnx_matches_torch(torch_vecs, quantized, min_cos):
    pytest.importorskip("onnxruntime")
    e = Embedder(backend="onnx", onnx_quantized=quantized)
    v = e.encode(TEXTS, batch_size=2)  # several batches, mixed lengths
    assert v.shape == torch_vecs.shape and v.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-4)
    cos = np.sum(v * torch_vecs, axis=1)
    assert cos.min() > min_cos, cos
    # Batching must not change the result for a text (padding is masked out; int8 runs one text at a time).
    np.testing.assert_allclose(e.encode([TEXTS[3]])[0], v[3], atol=1e-4)
    np.testing.assert_allclose(e.encode([TEXTS[0]])[0], v[0], atol=1e-4)
