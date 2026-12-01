"""
Export the sentence-embedding model to ONNX (fp32 + dynamic int8) for the
``MATCHER_EMBEDDING_BACKEND=onnx`` serving path.

    python -m backend.scripts.export_onnx            # writes models/onnx/
    python -m backend.scripts.export_onnx --check    # also compares against torch

The graph includes mean pooling and L2 normalisation, so it outputs the same
``sentence_embedding`` that sentence-transformers returns. The tokenizer is
copied next to it, so serving needs only ``onnxruntime`` + ``tokenizers`` (no
torch). Exporting itself needs torch, onnx and sentence-transformers.

Outputs (gitignored; rerun this script to recreate them):
    model.onnx         fp32, with onnxruntime's fused BERT kernels
    model.int8.onnx    dynamic int8 (per-channel MatMul and Attention weights)
    tokenizer.json     fast tokenizer
    export_info.json   model name, max tokens, dimension, opset
"""

import argparse
import json
import logging
import time
from pathlib import Path

import numpy as np

from backend.src.config import get_settings
from backend.src.nlp.embedder import ONNX_FP32, ONNX_INFO, ONNX_INT8, ONNX_TOKENIZER, _dimension, onnx_dir

log = logging.getLogger("export_onnx")

OPSET = 17


def _pooled_module(transformer):
    import torch

    class Pooled(torch.nn.Module):
        """Transformer -> masked mean pooling -> L2 normalise (MiniLM's sentence-transformers stack)."""

        def __init__(self, model):
            super().__init__()
            self.model = model

        def forward(self, input_ids, attention_mask, token_type_ids):
            hidden = self.model(input_ids=input_ids, attention_mask=attention_mask,
                                token_type_ids=token_type_ids).last_hidden_state
            mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
            summed = (hidden * mask).sum(dim=1)
            counts = mask.sum(dim=1).clamp(min=1e-9)
            pooled = summed / counts
            return torch.nn.functional.normalize(pooled, p=2.0, dim=1)

    return Pooled(transformer).eval()


def export(out_dir: Path, model_name: str, max_tokens: int) -> dict:
    import onnx
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from onnxruntime.transformers.optimizer import optimize_model
    from sentence_transformers import SentenceTransformer

    # Eager attention exports as plain MatMul/Softmax, which onnxruntime's BERT optimizer can fuse
    # into its Attention kernel; the SDPA export cannot be fused and is ~2x slower once quantised.
    st = SentenceTransformer(model_name, device="cpu", model_kwargs={"attn_implementation": "eager"})
    modules = [type(m).__name__ for m in st]
    pooling = st[1].get_config_dict() if len(modules) > 1 else {}
    mean = pooling.get("pooling_mode") == "mean" or pooling.get("pooling_mode_mean_tokens", False)
    if modules[:2] != ["Transformer", "Pooling"] or not mean:
        raise SystemExit(f"Only mean-pooled sentence-transformers models are supported, got {modules}")
    hf_model = st[0].auto_model.eval()
    cfg = hf_model.config
    tokenizer = st.tokenizer
    wrapped = _pooled_module(hf_model)

    out_dir.mkdir(parents=True, exist_ok=True)
    sample = tokenizer(["an example resume", "a longer example job description text"], padding=True,
                       truncation=True, max_length=max_tokens, return_tensors="pt")
    if "token_type_ids" not in sample:
        sample["token_type_ids"] = torch.zeros_like(sample["input_ids"])
    args = (sample["input_ids"], sample["attention_mask"], sample["token_type_ids"])
    axes = {"input_ids": {0: "batch", 1: "seq"}, "attention_mask": {0: "batch", 1: "seq"},
            "token_type_ids": {0: "batch", 1: "seq"}, "sentence_embedding": {0: "batch"}}

    raw = out_dir / "model.raw.onnx"
    with torch.no_grad():
        torch.onnx.export(wrapped, args, str(raw), input_names=["input_ids", "attention_mask", "token_type_ids"],
                          output_names=["sentence_embedding"], dynamic_axes=axes, opset_version=OPSET,
                          do_constant_folding=True, dynamo=False)

    # Fuse attention / LayerNorm / GELU into onnxruntime's transformer kernels.
    fp32 = out_dir / ONNX_FP32
    opt = optimize_model(str(raw), model_type="bert", num_heads=cfg.num_attention_heads,
                         hidden_size=cfg.hidden_size)
    fused = {k: v for k, v in opt.get_fused_operator_statistics().items() if v}
    if fused.get("Attention", 0) != cfg.num_hidden_layers:
        log.warning("Only %s of %d attention blocks were fused; the graph will be slower.",
                    fused.get("Attention", 0), cfg.num_hidden_layers)
    opt.save_model_to_file(str(fp32))
    raw.unlink()
    log.info("Wrote %s (%.1f MB), fused ops %s", fp32, fp32.stat().st_size / 1e6, fused)

    # Per-channel scales matter: per-tensor int8 drops mean cosine vs torch to ~0.94, per-channel keeps ~0.99.
    int8 = out_dir / ONNX_INT8
    quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8, per_channel=True,
                     op_types_to_quantize=["MatMul", "Attention"],
                     extra_options={"DefaultTensorType": onnx.TensorProto.FLOAT})
    log.info("Wrote %s (%.1f MB)", int8, int8.stat().st_size / 1e6)

    tokenizer.backend_tokenizer.save(str(out_dir / ONNX_TOKENIZER))
    info = {
        "model_name": model_name,
        "max_tokens": max_tokens,
        "dimension": int(_dimension(st)),
        "opset": OPSET,
        "fused_ops": fused,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (out_dir / ONNX_INFO).write_text(json.dumps(info, indent=2))
    return info


def check(n: int = 200) -> None:
    """Cosine agreement of each ONNX variant against torch on real resumes and jobs."""
    import pandas as pd

    from backend.src.nlp.embedder import Embedder
    from backend.src.ranking.corpus import job_document_text

    s = get_settings()
    jobs = pd.read_parquet(s.jobs_path).head(n - n // 2)
    resumes = pd.read_parquet(s.processed_dir / "resumes_clean.parquet").head(n // 2)
    texts = resumes["raw_text"].astype(str).tolist() + [job_document_text(r) for r in jobs.to_dict("records")]
    ref = Embedder(backend="torch").encode(texts)
    for quant in (False, True):
        e = Embedder(backend="onnx", onnx_quantized=quant)
        cos = np.sum(ref * e.encode(texts), axis=1)
        print(f"{'int8' if quant else 'fp32'}: mean cos {cos.mean():.5f}  min {cos.min():.5f}  (n={len(texts)})")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    s = get_settings()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=None, help="output directory (default: MATCHER_EMBEDDING_ONNX_DIR)")
    p.add_argument("--model", default=s.embedding_model)
    p.add_argument("--max-tokens", type=int, default=s.embedding_max_tokens)
    p.add_argument("--check", action="store_true", help="compare ONNX embeddings with torch afterwards")
    a = p.parse_args()
    info = export(a.out or onnx_dir(), a.model, a.max_tokens)
    print(json.dumps(info, indent=2))
    if a.check:
        check()


if __name__ == "__main__":
    main()
