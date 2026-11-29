"""Engine configuration. The URL comes from DATABASE_URL only (never from code)."""
from __future__ import annotations

import os
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_URL = "sqlite:///./.data/loop1.db"

# SQLAlchemy picks a DBAPI from the scheme. A bare `postgresql://` resolves to psycopg2,
# which this project does not install, so the scheme is rewritten to the psycopg 3 driver.
_SCHEME_ALIASES = {
    "postgres": "postgresql+psycopg",
    "postgresql": "postgresql+psycopg",
    "postgresql+psycopg": "postgresql+psycopg",
    "postgresql+psycopg2": "postgresql+psycopg2",
}


def normalise_url(url: str) -> str:
    """Rewrite a PostgreSQL URL to the psycopg 3 driver and reject unknown schemes.

    `postgresql://u:p@h:5432/db` becomes `postgresql+psycopg://u:p@h:5432/db`, which is the
    form this project's requirements actually install. A scheme that is neither SQLite nor
    PostgreSQL raises immediately instead of failing later inside the driver.
    """
    scheme, sep, rest = url.partition("://")
    if not sep:
        raise ValueError(f"DATABASE_URL is missing a scheme: {url[:24]}")
    lowered = scheme.lower()
    if lowered == "sqlite" or lowered.startswith("sqlite+"):
        return url
    if lowered in _SCHEME_ALIASES:
        return f"{_SCHEME_ALIASES[lowered]}://{rest}"
    raise ValueError(f"unsupported DATABASE_URL scheme: {scheme}")


class Base(DeclarativeBase):
    """Declarative base shared by every table in this stub."""


_engine = None
_factory: sessionmaker | None = None
_url: str | None = None


def configure(url: str | None = None) -> str:
    """Create (or recreate) the engine. Safe to call once per process."""
    global _engine, _factory, _url
    target = normalise_url(url or os.environ.get("DATABASE_URL") or DEFAULT_URL)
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
