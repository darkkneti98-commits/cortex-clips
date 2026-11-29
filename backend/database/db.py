from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.core import config

_is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 60} if _is_sqlite else {},
    pool_pre_ping=True,
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _pragma(dbapi_conn, _):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=60000")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    from backend.models import models  # noqa: F401

    Base.metadata.create_all(engine)
    _migrate()


def _migrate() -> None:
    """Adiciona colunas novas em bancos criados por versões anteriores."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    adds = {"videos": {"cover_path": "VARCHAR(800)", "batch": "VARCHAR(120)", "fingerprint": "VARCHAR(80)"}}
    with engine.begin() as conn:
        for table, cols in adds.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for col, typ in cols.items():
                if col not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))
        # índices para as consultas mais frequentes (vários perfis com milhares de vídeos/posts)
        if engine.dialect.name == "sqlite":
            for name, ddl in {
                "ix_videos_profile_status": "videos(profile_id, status)",
                "ix_clips_profile_status": "clips(profile_id, status)",
                "ix_clips_video": "clips(video_id)",
                "ix_contents_clip": "clip_contents(clip_id)",
                "ix_posts_profile_status": "posts(profile_id, status)",
                "ix_posts_status_time": "posts(status, scheduled_at)",
                "ix_posts_clip": "posts(clip_id)",
                "ix_jobs_status": "jobs(status)",
            }.items():
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {ddl}"))
