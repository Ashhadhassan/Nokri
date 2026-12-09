"""
Central configuration. Every path, model name and limit lives here and can be
overridden with an environment variable prefixed ``MATCHER_`` (e.g.
``MATCHER_MODELS_DIR=/srv/models``). Relative paths resolve against the
repository root, never against the current working directory.
"""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MATCHER_", env_file=".env", extra="ignore")

    # --- Locations -------------------------------------------------------
    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"

    # --- Models ----------------------------------------------------------
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_max_tokens: int = 256
    default_engine: str = "tfidf"  # best engine on the current benchmark
    rerank_candidates: int = 50

    # --- API limits ------------------------------------------------------
    max_upload_bytes: int = 2 * 1024 * 1024
    max_text_chars: int = 50_000
    cors_origins: List[str] = Field(default_factory=lambda: ["http://localhost:8501"])
    embedding_cache_size: int = 512

    # --- Derived paths ---------------------------------------------------
    @property
    def processed_dir(self) -> Path:
        return self._abs(self.data_dir) / "processed"

    @property
    def jobs_path(self) -> Path:
        return self.processed_dir / "jobs_cleaned.parquet"

    @property
    def taxonomy_path(self) -> Path:
        return self.processed_dir / "skills_taxonomy.json"

    @property
    def tfidf_path(self) -> Path:
        return self._abs(self.models_dir) / "tfidf_ranker.pkl"

    @property
    def faiss_index_path(self) -> Path:
        return self._abs(self.models_dir) / "faiss_index.bin"

    @property
    def faiss_meta_path(self) -> Path:
        return self._abs(self.models_dir) / "faiss_metadata.parquet"

    @property
    def lgbm_path(self) -> Path:
        return self._abs(self.models_dir) / "lgbm_ranker.txt"

    @property
    def lgbm_calibration_path(self) -> Path:
        return self._abs(self.models_dir) / "lgbm_calibration.json"

    @property
    def score_calibration_path(self) -> Path:
        return self._abs(self.models_dir) / "score_calibration.json"

    @property
    def feedback_path(self) -> Path:
        return self._abs(self.data_dir) / "logs" / "feedback.jsonl"

    @staticmethod
    def _abs(p: Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else PROJECT_ROOT / p

    # --- Production infrastructure (all optional: empty = zero-infra local mode)
    database_url: str = ""  # SQLAlchemy URL for feedback; empty = SQLite in data/logs/feedback.db
    redis_url: str = ""  # shared rate limits + /rank cache; empty = in-process fallbacks
    api_keys: List[str] = Field(default_factory=list)  # JSON list; empty = auth disabled
    # JSON list of keys allowed on /admin/*. Empty: admin is open only when auth is disabled (local dev).
    admin_api_keys: List[str] = Field(default_factory=list)
    rate_limit_requests: int = 120  # per identity per window; 0 disables
    rate_limit_window_s: int = 60
    rank_cache_ttl_s: int = 300  # 0 disables the /rank response cache
    rank_cache_max_entries: int = 1024  # in-process cache only
    metrics_enabled: bool = True

    # --- Embedding backend (appended) ------------------------------------
    embedding_backend: str = "torch"  # "torch" (sentence-transformers) or "onnx" (onnxruntime, no torch)
    embedding_onnx_dir: Optional[Path] = None  # default: <models_dir>/onnx
    embedding_onnx_quantized: bool = False  # use the dynamic-int8 graph instead of fp32
    embedding_num_threads: int = 0  # intra-op threads for encoding; 0 = runtime default (all cores)


@lru_cache
def get_settings() -> Settings:
    return Settings()


class MissingArtifactError(RuntimeError):
    """Raised when a model artifact has not been built yet."""

    def __init__(self, path: Path, reason: str = "not found"):
        super().__init__(
            f"Model artifact {reason}: {path}\n"
            "Build it with:  python -m backend.scripts.build_artifacts"
        )
