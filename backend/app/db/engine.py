"""Synchronous SQLAlchemy 2.x engine configuration for Neon PostgreSQL (Psycopg 3)."""

import logging
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from app.core.config import Settings, get_settings

logger = logging.getLogger("app.db")

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class DatabaseConfigError(RuntimeError):
    """Raised when database configuration is missing or invalid."""


def _normalize_postgres_url(raw_url: str) -> tuple[URL, dict[str, Any]]:
    """Parse and normalize a PostgreSQL URL for synchronous Psycopg 3."""
    try:
        parsed = make_url(raw_url)
    except ArgumentError as exc:
        raise DatabaseConfigError(
            "Invalid DATABASE_URL format. Expected a valid PostgreSQL URL."
        ) from exc

    if parsed.get_backend_name() != "postgresql":
        raise DatabaseConfigError(
            "Unsupported database backend in DATABASE_URL. PostgreSQL is required."
        )

    driver = parsed.get_driver_name()
    if driver in ("", "psycopg2"):
        parsed = parsed.set(drivername="postgresql+psycopg")
    elif driver != "psycopg":
        raise DatabaseConfigError(
            f"Unsupported PostgreSQL driver '{driver}'. "
            "Use 'postgresql://' or 'postgresql+psycopg://'."
        )

    # Bound TCP connection establishment to 5s so readiness/requests do not hang
    # on unreachable database endpoints while preserving URL-supplied overrides.
    connect_args: dict[str, Any] = {}
    if "connect_timeout" not in parsed.query:
        connect_args["connect_timeout"] = 5
    host = (parsed.host or "").lower()
    if "sslmode" not in parsed.query and host not in _LOCAL_HOSTS:
        connect_args["sslmode"] = "require"

    return parsed, connect_args


def build_engine(settings: Settings | None = None) -> Engine:
    """Build a synchronous SQLAlchemy Engine from application settings."""
    active_settings = settings or get_settings()
    secret_url = active_settings.DATABASE_URL

    if secret_url is None or not secret_url.get_secret_value().strip():
        raise DatabaseConfigError(
            "DATABASE_URL is not configured. Set DATABASE_URL in the environment "
            "or backend/.env."
        )

    url, connect_args = _normalize_postgres_url(secret_url.get_secret_value().strip())

    # Sensible connection pool defaults for Neon serverless PostgreSQL
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=300,
        pool_timeout=30,
        echo=False,
        connect_args=connect_args,
    )


@lru_cache
def get_engine() -> Engine:
    """Return a cached SQLAlchemy Engine instance."""
    return build_engine()


def verify_database_connectivity(engine: Engine | None = None) -> bool:
    """Verify database connectivity by executing a lightweight SELECT 1 query."""
    target_engine = engine or get_engine()
    try:
        with target_engine.connect() as connection:
            value = connection.execute(text("SELECT 1")).scalar_one()
        logger.info("Database connectivity check succeeded (SELECT 1 -> %s).", value)
        return value == 1
    except SQLAlchemyError as exc:
        logger.error("Database connectivity check failed (%s).", type(exc).__name__)
        raise
