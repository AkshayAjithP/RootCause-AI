"""Tests for environment configuration validation, logging formats, and startup docs."""

import io
import json
import logging
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.logging import (  # noqa: E402
    CorrelationIdFilter,
    JsonLogFormatter,
    SensitiveDataFilter,
    correlation_id_ctx,
)
from app.main import create_app  # noqa: E402

_STRONG_JWT = "a" * 40
_VALID_PG = "postgresql+psycopg://user:supersecretpass@ep-demo.aws.neon.tech/neondb?sslmode=require"


def _make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_valid_development_and_test_configs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    monkeypatch.delenv("ENABLE_DOCS", raising=False)
    monkeypatch.delenv("COOKIE_SECURE", raising=False)

    dev = _make_settings(APP_ENV="development")
    assert dev.effective_log_format == "text"
    assert dev.enable_docs is True
    assert dev.cookie_secure is False

    test_cfg = _make_settings(APP_ENV="test")
    assert test_cfg.effective_log_format == "text"
    assert test_cfg.enable_docs is True


def test_valid_staging_and_production_configs() -> None:
    staging = _make_settings(
        APP_ENV="staging",
        DATABASE_URL=_VALID_PG,
        JWT_SECRET_KEY=_STRONG_JWT,
        CORS_ORIGINS=["https://staging.example.com"],
        FRONTEND_BASE_URL="https://staging.example.com",
    )
    assert staging.effective_log_format == "json"
    assert staging.enable_docs is True
    assert staging.cookie_secure is True

    prod = _make_settings(
        APP_ENV="production",
        DATABASE_URL=_VALID_PG,
        JWT_SECRET_KEY=_STRONG_JWT,
        CORS_ORIGINS=["https://app.example.com"],
        FRONTEND_BASE_URL="https://app.example.com",
    )
    assert prod.effective_log_format == "json"
    assert prod.enable_docs is False
    assert prod.cookie_secure is True


@pytest.mark.parametrize(
    "bad_url",
    [
        "postgresql+asyncpg://user:pass@localhost:5432/db",
        "mysql://user:pass@localhost:3306/db",
        "sqlite:///./local.db",
        "postgresql://user:pass@/db",
    ],
)
def test_unsupported_or_invalid_database_urls_rejected(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        _make_settings(APP_ENV="development", DATABASE_URL=bad_url)


@pytest.mark.parametrize("env_name", ["staging", "production"])
def test_staging_and_production_reject_missing_db_or_secrets(
    env_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)

    # Missing DATABASE_URL
    with pytest.raises(ValidationError, match="DATABASE_URL is required"):
        _make_settings(
            APP_ENV=env_name,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # Missing JWT_SECRET_KEY
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY is required"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # Weak JWT_SECRET_KEY
    with pytest.raises(ValidationError, match="at least 32 characters"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY="short-secret",
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )


@pytest.mark.parametrize("env_name", ["staging", "production"])
def test_staging_and_production_reject_debug_wildcard_http_and_implicit_origins(
    env_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)

    # DEBUG=True rejected
    with pytest.raises(ValidationError, match="DEBUG must be False"):
        _make_settings(
            APP_ENV=env_name,
            DEBUG=True,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # Missing explicit CORS_ORIGINS
    with pytest.raises(ValidationError, match="CORS_ORIGINS must be explicitly"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # Wildcard CORS rejected
    with pytest.raises(ValidationError, match="Wildcard '\\*' is not permitted"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=["*"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # HTTP CORS origin rejected
    with pytest.raises(ValidationError, match="must use HTTPS"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=[f"http://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"https://{env_name}.example.com",
        )

    # Missing explicit FRONTEND_BASE_URL
    with pytest.raises(ValidationError, match="FRONTEND_BASE_URL must be explicitly"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
        )

    # HTTP FRONTEND_BASE_URL rejected
    with pytest.raises(ValidationError, match="FRONTEND_BASE_URL must use HTTPS"):
        _make_settings(
            APP_ENV=env_name,
            DATABASE_URL=_VALID_PG,
            JWT_SECRET_KEY=_STRONG_JWT,
            CORS_ORIGINS=[f"https://{env_name}.example.com"],
            FRONTEND_BASE_URL=f"http://{env_name}.example.com",
        )


def test_text_and_json_logging_redact_secrets() -> None:
    token = correlation_id_ctx.set("corr-log-123")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Connect %s with Bearer super.jwt.token and password=mysecret",
            args=(_VALID_PG,),
            exc_info=None,
        )
        CorrelationIdFilter().filter(record)
        SensitiveDataFilter().filter(record)

        text_fmt = logging.Formatter("[%(correlation_id)s] %(message)s")
        text_out = text_fmt.format(record)
        assert "corr-log-123" in text_out
        assert "supersecretpass" not in text_out
        assert "super.jwt.token" not in text_out
        assert "mysecret" not in text_out

        json_out = JsonLogFormatter().format(record)
        parsed = json.loads(json_out)
        assert parsed["severity"] == "INFO"
        assert parsed["correlation_id"] == "corr-log-123"
        assert parsed["logger"] == "app.test"
        assert "supersecretpass" not in parsed["message"]
        assert "super.jwt.token" not in parsed["message"]
        assert "mysecret" not in parsed["message"]
    finally:
        correlation_id_ctx.reset(token)


def test_production_docs_disabled_by_default_and_overridable_with_safe_startup_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("DATABASE_URL", _VALID_PG)
    monkeypatch.setenv("JWT_SECRET_KEY", _STRONG_JWT)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    monkeypatch.setenv("FRONTEND_BASE_URL", "https://app.example.com")
    monkeypatch.delenv("ENABLE_DOCS", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    get_settings.cache_clear()

    buf = io.StringIO()
    startup_logger = logging.getLogger("app.startup")
    prev_level = startup_logger.level
    startup_logger.setLevel(logging.INFO)
    capture_handler = logging.StreamHandler(buf)
    startup_logger.addHandler(capture_handler)

    try:
        app_default = create_app()
        captured = buf.getvalue()
        client_default = TestClient(app_default)
        assert client_default.get("/docs").status_code == 404
        assert client_default.get("/redoc").status_code == 404
        assert client_default.get("/openapi.json").status_code == 404

        assert "env=production" in captured
        assert "docs_enabled=False" in captured
        assert "supersecretpass" not in captured
        assert _STRONG_JWT not in captured

        monkeypatch.setenv("ENABLE_DOCS", "true")
        get_settings.cache_clear()
        app_override = create_app()
        client_override = TestClient(app_override)
        assert client_override.get("/docs").status_code == 200
        assert client_override.get("/openapi.json").status_code == 200
    finally:
        startup_logger.removeHandler(capture_handler)
        startup_logger.setLevel(prev_level)
        get_settings.cache_clear()
