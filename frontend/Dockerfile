# UI image: a thin HTTP client of the API, no ML dependencies.
# Build from the repo root:  docker build -f frontend/Dockerfile -t matcher-ui .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY frontend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY frontend/ ./frontend/
COPY docs/benchmark_results.json ./docs/benchmark_results.json

RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8501
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=4)"

CMD ["streamlit", "run", "frontend/app.py", "--server.port", "8501", "--server.address", "0.0.0.0", "--browser.gatherUsageStats", "false"]
