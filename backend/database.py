"""Shared SQLAlchemy database primitives.

The application does not create schema automatically.  Deployments must supply
``DATABASE_URL`` and apply their database change process before enabling
persistence.  This keeps imports safe for existing file- and memory-based
features that do not use the database.
"""
from __future__ import annotations

import os
from typing import Generator, Optional

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Base class for persistent backend models."""


_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def get_engine() -> Engine:
    """Return the configured database engine without creating any schema."""
    global _engine
    if _engine is None:
        database_url = os.getenv("DATABASE_URL", "").strip()
        if not database_url:
            raise RuntimeError("DATABASE_URL must be configured before database persistence is enabled.")
        _engine = create_engine(database_url, pool_pre_ping=True)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the shared session factory for explicitly enabled persistence."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    """Yield a database session for API code that explicitly opts into it."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
