"""SQLAlchemy engine, declarative base and the session factory."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

_factory: sessionmaker[Session] = SessionLocal


def session_factory() -> sessionmaker[Session]:
    """The factory used by the API and the workers (tests point it at a test database)."""
    return _factory


def set_session_factory(factory: sessionmaker[Session]) -> None:
    global _factory
    _factory = factory


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with session_factory()() as session:
        yield session
