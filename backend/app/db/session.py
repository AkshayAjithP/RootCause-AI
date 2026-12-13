"""Synchronous SQLAlchemy session management and FastAPI dependency."""

from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
import logging

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import DatabaseUnavailableException
from app.db.engine import DatabaseConfigError, get_engine

logger = logging.getLogger("app.db")


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """Return a cached sessionmaker bound to the shared application Engine."""
    engine = get_engine()
    return sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def create_session() -> Session:
    """Create a new SQLAlchemy Session from the shared session factory."""
    factory = get_session_factory()
    return factory()


@contextmanager
def transactional_session(session: Session) -> Generator[Session, None, None]:
    """Commit on clean exit and roll back on any exception.

    Use this helper for explicit write units of work instead of auto-committing
    every HTTP request.
    """
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding one SQLAlchemy Session per request.

    Sessions are never auto-committed; callers control commit boundaries.
    Any unhandled exception triggers a rollback, and sessions are always closed.
    """
    try:
        session = create_session()
    except DatabaseConfigError as exc:
        logger.error("Database configuration error (%s).", type(exc).__name__)
        raise DatabaseUnavailableException() from exc

    try:
        yield session
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("Database session error (%s).", type(exc).__name__)
        raise DatabaseUnavailableException() from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
