"""SQLAlchemy 2 sync engine/session. SQLite for dev/tests, Postgres when configured."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _engine_for(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


settings = get_settings()
engine = _engine_for(settings.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_engine(url: str | None = None):
    return _engine_for(url) if url else engine


def create_session_factory(url: str):
    eng = _engine_for(url)
    return sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False), eng
