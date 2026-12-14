"""Database connectivity, session management, Base conventions, and Alembic migration tests."""

import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import DateTime, MetaData, String, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.db.engine import (  # noqa: E402
    DatabaseConfigError,
    _normalize_postgres_url,
    build_engine,
    verify_database_connectivity,
)
from app.db.session import create_session, get_db, transactional_session  # noqa: E402
from app.models.base import (  # noqa: E402
    NAMING_CONVENTION,
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


def _require_isolated_test_db_url() -> str:
    """Guard against ever running destructive DB/Alembic tests on Neon."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        pytest.skip("DATABASE_URL is not set; skipping PostgreSQL integration test.")
    lowered = raw.lower()
    if "neon.tech" in lowered or "/neondb" in lowered:
        pytest.fail(
            "Refusing to run destructive database tests against Neon/neondb."
        )
    return raw


class _TestBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _SampleItem(UUIDPrimaryKeyMixin, TimestampMixin, _TestBase):
    __tablename__ = "wp07_sample_items"

    label: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)


def test_normalize_postgres_url_and_ssl_rules() -> None:
    local_url, local_args = _normalize_postgres_url(
        "postgresql://postgres:postgres@localhost:5432/rootcause_test"
    )
    assert local_url.drivername in ("postgresql", "postgresql+psycopg")
    assert "sslmode" not in local_args
    assert local_args.get("connect_timeout") == 5

    remote_url, remote_args = _normalize_postgres_url(
        "postgresql+psycopg2://user:pass@db.example.com:5432/appdb"
    )
    assert remote_url.drivername == "postgresql+psycopg"
    assert remote_args.get("sslmode") == "require"
    assert remote_args.get("connect_timeout") == 5

    custom_timeout_url, custom_timeout_args = _normalize_postgres_url(
        "postgresql+psycopg://user:pass@db.example.com:5432/appdb?connect_timeout=10"
    )
    assert custom_timeout_url.drivername == "postgresql+psycopg"
    assert "connect_timeout" not in custom_timeout_args

    with pytest.raises(DatabaseConfigError):
        _normalize_postgres_url("sqlite:///./test.db")

    with pytest.raises(DatabaseConfigError):
        _normalize_postgres_url("postgresql+asyncpg://user:pass@localhost:5432/db")


def test_base_metadata_and_naming_conventions() -> None:
    assert "uq" in NAMING_CONVENTION
    assert "fk" in NAMING_CONVENTION
    assert "pk" in NAMING_CONVENTION
    assert Base.metadata.naming_convention == NAMING_CONVENTION
    table = _TestBase.metadata.tables["wp07_sample_items"]
    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.type.timezone is True
    assert isinstance(table.c.updated_at.type, DateTime)
    assert table.c.updated_at.type.timezone is True


def test_database_connectivity_and_session_commit_rollback() -> None:
    db_url = _require_isolated_test_db_url()
    get_settings.cache_clear()
    engine = build_engine()
    try:
        assert verify_database_connectivity(engine) is True

        # Verify get_db dependency yields and closes a session cleanly
        gen = get_db()
        dep_session = next(gen)
        assert dep_session.execute(text("SELECT 1")).scalar_one() == 1
        with pytest.raises(StopIteration):
            next(gen)

        # Verify transactional commit and rollback on an isolated temp table
        _SampleItem.__table__.drop(bind=engine, checkfirst=True)
        _SampleItem.__table__.create(bind=engine, checkfirst=True)
        try:
            s1 = create_session()
            try:
                with transactional_session(s1):
                    item = _SampleItem(
                        id=uuid.uuid4(),
                        label="committed-item",
                        created_at=datetime.now(UTC),
                        updated_at=datetime.now(UTC),
                    )
                    s1.add(item)
            finally:
                s1.close()

            s2 = create_session()
            try:
                with pytest.raises(RuntimeError, match="force rollback"):
                    with transactional_session(s2):
                        s2.add(_SampleItem(label="rolled-back-item"))
                        raise RuntimeError("force rollback")
            finally:
                s2.close()

            s3 = create_session()
            try:
                labels = list(s3.scalars(select(_SampleItem.label)).all())
                assert labels == ["committed-item"]
            finally:
                s3.close()
        finally:
            _SampleItem.__table__.drop(bind=engine, checkfirst=True)
    finally:
        engine.dispose()
        assert db_url


def test_alembic_upgrade_downgrade_reupgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    base_url = _require_isolated_test_db_url()
    separator = "&" if "?" in base_url else "?"
    schema_url = f"{base_url}{separator}options=-csearch_path%3Dwp07_alembic_test"

    # Prepare an isolated schema so pre-existing tables/versions never interfere
    get_settings.cache_clear()
    base_engine = build_engine()
    try:
        with base_engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS wp07_alembic_test CASCADE"))
            conn.execute(text("CREATE SCHEMA wp07_alembic_test"))
    finally:
        base_engine.dispose()

    monkeypatch.setenv("DATABASE_URL", schema_url)
    get_settings.cache_clear()

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    try:
        command.upgrade(alembic_cfg, "head")

        schema_engine = build_engine()
        try:
            inspector = inspect(schema_engine)
            assert "alembic_version" in inspector.get_table_names(
                schema="wp07_alembic_test"
            )
        finally:
            schema_engine.dispose()

        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")
    finally:
        monkeypatch.setenv("DATABASE_URL", base_url)
        get_settings.cache_clear()
        cleanup_engine = build_engine()
        try:
            with cleanup_engine.begin() as conn:
                conn.execute(text("DROP SCHEMA IF EXISTS wp07_alembic_test CASCADE"))
        finally:
            cleanup_engine.dispose()
