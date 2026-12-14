"""Alembic migration environment for RootCause AI."""

import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import Connection

from alembic import context

# Ensure backend/ is importable when running alembic CLI
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.db.engine import DatabaseConfigError, _normalize_postgres_url, build_engine  # noqa: E402
from app.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _configure_context(*, connection: Connection | None = None, url: str | None = None) -> None:
    """Configure Alembic context with shared metadata and comparison flags."""
    common_kwargs = {
        "target_metadata": target_metadata,
        "compare_type": True,
        "compare_server_default": True,
    }
    if connection is not None:
        context.configure(connection=connection, **common_kwargs)
    else:
        context.configure(
            url=url,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            **common_kwargs,
        )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode using DATABASE_URL from Settings."""
    settings = get_settings()
    if settings.DATABASE_URL is None or not settings.DATABASE_URL.get_secret_value().strip():
        raise DatabaseConfigError(
            "DATABASE_URL is not configured. Set DATABASE_URL in the environment "
            "or backend/.env."
        )
    parsed_url, _ = _normalize_postgres_url(settings.DATABASE_URL.get_secret_value().strip())
    _configure_context(url=parsed_url.render_as_string(hide_password=False))

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using the application SQLAlchemy Engine."""
    provided_connection = config.attributes.get("connection")
    if provided_connection is not None:
        _configure_context(connection=provided_connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    settings = get_settings()
    connectable = build_engine(settings)

    try:
        with connectable.connect() as connection:
            _configure_context(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
