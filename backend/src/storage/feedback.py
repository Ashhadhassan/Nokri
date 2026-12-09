"""
Feedback storage behind a small interface.

``SQLFeedbackStore`` works with any SQLAlchemy URL. With no
``MATCHER_DATABASE_URL`` it uses a SQLite file under ``data/logs/`` so local
runs and tests need no database server; compose points it at Postgres.

Privacy rule: the store only ever receives a *hash* of the resume identifier.
Raw resume text never reaches this module.

Schema management: ``init()`` runs ``metadata.create_all``. That is idempotent
and enough for one append-only table. Switch to Alembic once a column has to
change on a database that already holds data (create_all never alters tables).
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

from sqlalchemy import Boolean, DateTime, Integer, String, case, create_engine, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

log = logging.getLogger(__name__)


def hash_resume_id(resume_id: Optional[str]) -> str:
    """Stable, non-reversible identifier for a resume (16 hex chars of SHA-256)."""
    return hashlib.sha256((resume_id or "").encode()).hexdigest()[:16]


class Base(DeclarativeBase):
    pass


class FeedbackRow(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resume_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    engine: Mapped[Optional[str]] = mapped_column(String(20))
    thumbs_up: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(String(1000))
    model_version: Mapped[Optional[str]] = mapped_column(String(40))
    request_id: Mapped[Optional[str]] = mapped_column(String(64))


@dataclass(frozen=True)
class FeedbackRecord:
    job_id: str
    resume_hash: str
    thumbs_up: bool
    engine: Optional[str] = None
    notes: Optional[str] = None
    model_version: Optional[str] = None
    request_id: Optional[str] = None
    ts: Optional[datetime] = None
    id: Optional[int] = None


class FeedbackStore(Protocol):
    def init(self) -> None: ...

    def add(self, record: FeedbackRecord) -> int: ...

    def recent(self, limit: int = 100) -> List[FeedbackRecord]: ...

    def count(self) -> int: ...

    def stats(self, days: int = 7, now: Optional[datetime] = None) -> "FeedbackStats": ...

    def ping(self) -> bool: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class FeedbackStats:
    total: int
    thumbs_up: int
    by_engine: Dict[str, Tuple[int, int]]  # engine -> (total, thumbs up); NULL engine reported as "unknown"
    per_day: List[Tuple[str, int]]  # (ISO date, rows), oldest first, one entry per day including zeros

    @property
    def up_rate(self) -> Optional[float]:
        return self.thumbs_up / self.total if self.total else None


def _aware(ts: Optional[datetime]) -> Optional[datetime]:
    """SQLite drops the timezone; every timestamp we write is UTC."""
    return ts.replace(tzinfo=timezone.utc) if ts is not None and ts.tzinfo is None else ts


def default_sqlite_url(logs_dir: Path) -> str:
    return f"sqlite:///{(Path(logs_dir) / 'feedback.db').as_posix()}"


def _is_memory_sqlite(url: str) -> bool:
    return url in ("sqlite://", "sqlite:///:memory:")


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if _is_memory_sqlite(url):
            kwargs["poolclass"] = StaticPool  # one shared connection, or each thread sees an empty DB
        return create_engine(url, **kwargs)
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


class SQLFeedbackStore:
    def __init__(self, url: str):
        self.url = url
        self.engine = make_engine(url)

    @property
    def backend(self) -> str:
        return self.engine.dialect.name

    def init(self) -> None:
        if self.backend == "sqlite" and not _is_memory_sqlite(self.url):
            Path(self.url.split("///", 1)[1]).parent.mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(self.engine)
        log.info("Feedback store ready (%s)", self.backend)

    def add(self, record: FeedbackRecord) -> int:
        row = FeedbackRow(
            ts=record.ts or datetime.now(timezone.utc),
            job_id=record.job_id,
            resume_hash=record.resume_hash,
            engine=record.engine,
            thumbs_up=record.thumbs_up,
            notes=record.notes,
            model_version=record.model_version,
            request_id=record.request_id,
        )
        with Session(self.engine) as s, s.begin():
            s.add(row)
            s.flush()
            return row.id

    def recent(self, limit: int = 100) -> List[FeedbackRecord]:
        with Session(self.engine) as s:
            rows = s.scalars(select(FeedbackRow).order_by(FeedbackRow.id.desc()).limit(limit)).all()
            return [FeedbackRecord(id=r.id, ts=_aware(r.ts), job_id=r.job_id, resume_hash=r.resume_hash,
                                   engine=r.engine, thumbs_up=r.thumbs_up, notes=r.notes,
                                   model_version=r.model_version, request_id=r.request_id) for r in rows]

    def count(self) -> int:
        with Session(self.engine) as s:
            return s.scalar(select(func.count()).select_from(FeedbackRow)) or 0

    def stats(self, days: int = 7, now: Optional[datetime] = None) -> FeedbackStats:
        """Aggregates for the admin dashboard, computed in SQL (portable across SQLite and Postgres)."""
        now = now or datetime.now(timezone.utc)
        up = func.sum(case((FeedbackRow.thumbs_up.is_(True), 1), else_=0))
        first_day = (now - timedelta(days=days - 1)).date()
        since = datetime.combine(first_day, time.min, tzinfo=timezone.utc)
        with Session(self.engine) as s:
            total, ups = s.execute(select(func.count(FeedbackRow.id), up)).one()
            by_engine = {
                (engine or "unknown"): (int(n), int(u or 0))
                for engine, n, u in s.execute(
                    select(FeedbackRow.engine, func.count(FeedbackRow.id), up).group_by(FeedbackRow.engine))
            }
            # Bucket by UTC day in Python: date functions differ between SQLite and Postgres,
            # and the window is small (one timestamp per row of the last few days).
            per_day = {first_day + timedelta(days=i): 0 for i in range(days)}
            for (ts,) in s.execute(select(FeedbackRow.ts).where(FeedbackRow.ts >= since)):
                day = _aware(ts).astimezone(timezone.utc).date()
                if day in per_day:
                    per_day[day] += 1
        return FeedbackStats(total=int(total or 0), thumbs_up=int(ups or 0), by_engine=by_engine,
                             per_day=[(d.isoformat(), c) for d, c in per_day.items()])

    def ping(self) -> bool:
        try:
            with self.engine.connect() as c:
                c.exec_driver_sql("SELECT 1")
            return True
        except Exception as e:  # noqa: BLE001 - any driver error means "not reachable"
            log.warning("feedback store ping failed: %s", type(e).__name__)
            return False

    def close(self) -> None:
        self.engine.dispose()


def build_feedback_store(database_url: str, logs_dir: Path) -> SQLFeedbackStore:
    """``database_url`` wins; otherwise a SQLite file in ``logs_dir`` (zero-infrastructure mode)."""
    return SQLFeedbackStore(database_url or default_sqlite_url(logs_dir))
