"""Engine configuration. The URL comes from DATABASE_URL only (never from code)."""
from __future__ import annotations

import os
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_URL = "sqlite:///./.data/loop1.db"


class Base(DeclarativeBase):
    """Declarative base shared by every table in this stub."""


_engine = None
_factory: sessionmaker | None = None
_url: str | None = None


def configure(url: str | None = None) -> str:
    """Create (or recreate) the engine. Safe to call once per process."""
    global _engine, _factory, _url
    target = url or os.environ.get("DATABASE_URL") or DEFAULT_URL
    if _engine is not None:
        _engine.dispose()
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if target.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        relative = target.split("sqlite:///")[-1]
        folder = os.path.dirname(os.path.abspath(relative))
        if folder:
            os.makedirs(folder, exist_ok=True)
    _engine = create_engine(target, **kwargs)
    _factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    _url = target
    return target


def engine():
    if _engine is None:
        configure()
    return _engine


def database_url() -> str:
    return _url or configure()


def session_factory() -> sessionmaker:
    if _factory is None:
        configure()
    assert _factory is not None
    return _factory


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the caller."""
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()


def create_all() -> None:
    from backend import models  # noqa: F401  (registers the mappers)

    Base.metadata.create_all(bind=engine())
