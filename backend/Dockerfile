# API image. Build from the repo root:  docker build -f backend/Dockerfile -t matcher-api .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# CPU-only torch keeps the image ~2 GB smaller than the default CUDA wheel.
RUN pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Bake the embedding model into the image so containers start without network access.
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('sentence-transformers/all-MiniLM-L6-v2'); S('BAAI/bge-small-en-v1.5')"

COPY pyproject.toml ./
COPY backend/ ./backend/
COPY data/processed/ ./data/processed/
COPY data/samples/ ./data/samples/
COPY models/lgbm_ranker.txt models/lgbm_calibration.json ./models/

# TF-IDF and FAISS artifacts are built from the committed corpus at image build time.
RUN python -m backend.scripts.build_artifacts

# ONNX export of the embedder (fp32 + int8) so MATCHER_EMBEDDING_BACKEND=onnx works at runtime.
# `onnx` is only needed to quantise, so it is installed and removed in the same layer.
RUN pip install onnx==1.23.2 && python -m backend.scripts.export_onnx && pip uninstall -y onnx

RUN useradd --create-home --uid 1000 app && mkdir -p /app/data/logs && chown -R app /app/data/logs
USER app

ENV HF_HUB_OFFLINE=1 \
    WEB_CONCURRENCY=1
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health/ready', timeout=4)"

# uvicorn reads WEB_CONCURRENCY for the worker count.
CMD ["uvicorn", "backend.src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
