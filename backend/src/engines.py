"""
Loads ranking engines from artifacts. TF-IDF is required; FAISS and LightGBM
are optional so a slim deployment can run lexical matching only.
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, Optional

from backend.src.config import MissingArtifactError, get_settings
from backend.src.ranking.base import BaseJobRanker

log = logging.getLogger(__name__)


@dataclass
class EngineRegistry:
    engines: Dict[str, BaseJobRanker] = field(default_factory=dict)
    errors: Dict[str, str] = field(default_factory=dict)
    default: str = "tfidf"

    def get(self, name: Optional[str]) -> BaseJobRanker:
        key = (name or self.default).lower()
        if key not in self.engines:
            reason = self.errors.get(key, "unknown engine")
            raise KeyError(f"Engine '{key}' is not available ({reason}).")
        return self.engines[key]

    @property
    def total_indexed(self) -> int:
        tfidf = self.engines.get("tfidf")
        return getattr(tfidf, "total_indexed", 0) if tfidf else 0


def load_engines(with_dense: bool = True, calibrate: bool = True) -> EngineRegistry:
    from backend.src.ranking.tfidf_ranker import TFIDFJobRanker

    settings = get_settings()
    reg = EngineRegistry()
    tfidf = TFIDFJobRanker.load()  # required: raises MissingArtifactError with build instructions
    reg.engines["tfidf"] = tfidf
    log.info("Loaded TF-IDF engine (%d distinct jobs)", tfidf.total_indexed)

    if with_dense:
        try:
            from backend.src.ranking.faiss_retriever import FAISSDenseRetriever

            faiss_r = FAISSDenseRetriever.load()
            faiss_r.embedder.encode(["warm-up"])  # load the model now, not on the first request
            reg.engines["faiss"] = faiss_r
            log.info("Loaded FAISS engine (%d vectors)", faiss_r.index.ntotal)
        except (MissingArtifactError, ImportError) as e:
            reg.errors["faiss"] = str(e).splitlines()[0]
            log.warning("FAISS engine unavailable: %s", e)

        if "faiss" in reg.engines:
            try:
                from backend.src.ranking.lgbm_ranker import TwoStageLGBMRanker

                reg.engines["lgbm"] = TwoStageLGBMRanker.load(reg.engines["faiss"], tfidf)
                log.info("Loaded LightGBM re-ranker")
            except (MissingArtifactError, ValueError) as e:
                reg.errors["lgbm"] = str(e).splitlines()[0]
                log.warning("LightGBM engine unavailable: %s", e)
        else:
            reg.errors.setdefault("lgbm", "needs the FAISS engine")

    reg.default = settings.default_engine if settings.default_engine in reg.engines else "tfidf"
    if calibrate:
        load_calibrations(reg)
    return reg


def load_calibrations(reg: EngineRegistry) -> None:
    """Score calibration for fit bands (models/score_calibration.json). Computed and
    saved on first use when missing, so a fresh clone works; a failure only
    disables fit info, never the engine."""
    from backend.src.matching.fit import calibration_for

    for name, engine in reg.engines.items():
        try:
            calibration_for(engine, persist=True)
        except Exception as e:  # noqa: BLE001
            log.warning("Score calibration for %s unavailable: %s", name, e)
