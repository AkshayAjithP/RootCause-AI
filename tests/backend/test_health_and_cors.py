"""Backend integration tests for health endpoints, CORS, and correlation IDs."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

client = TestClient(create_app())


def test_root_endpoint() -> None:
    response = client.get("/", headers={"X-Correlation-ID": "test-root-id"})
    assert response.status_code == 200
    assert response.json() == {"name": "RootCause AI", "status": "ok"}
    assert response.headers.get("X-Correlation-ID") == "test-root-id"


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "RootCause AI"
    assert body["version"] == "0.1.0"
    assert body["status"] == "healthy"
    assert "environment" in body
    assert response.headers.get("X-Correlation-ID")


def test_ready_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.health.get_settings",
        lambda: Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/rootcause_test",
        ),
    )
    monkeypatch.setattr(
        "app.services.health.verify_database_connectivity",
        lambda: True,
    )

    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["application"]["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ready"
    assert response.headers.get("X-Correlation-ID")


def test_ready_endpoint_database_failure_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failing_db_check() -> bool:
        raise SQLAlchemyError("connection refused")

    monkeypatch.setattr(
        "app.api.health.get_settings",
        lambda: Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/rootcause_test",
        ),
    )
    monkeypatch.setattr(
        "app.services.health.verify_database_connectivity",
        _failing_db_check,
    )

    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["application"]["status"] == "ready"
    assert body["checks"]["database"]["status"] == "unavailable"
    assert response.headers.get("X-Correlation-ID")

    # Liveness (/health) remains independent of database availability
    health_response = client.get("/health")
    assert health_response.status_code == 200
    assert health_response.json()["status"] == "healthy"


def test_ready_endpoint_unexpected_exception_returns_503_without_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _unexpected_error() -> bool:
        raise RuntimeError("postgresql://secret_user:secret_pass@db.internal/app")

    monkeypatch.setattr(
        "app.api.health.get_settings",
        lambda: Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/rootcause_test",
        ),
    )
    monkeypatch.setattr(
        "app.services.health.verify_database_connectivity",
        _unexpected_error,
    )

    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "unavailable"
    assert "secret_pass" not in response.text
    assert "RuntimeError" not in response.text


def test_ready_endpoint_missing_database_url_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.api.health.get_settings",
        lambda: Settings(APP_ENV="development", DATABASE_URL=None),
    )

    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["application"]["status"] == "ready"
    assert body["checks"]["database"]["status"] == "unavailable"


def test_cors_preflight_allows_frontend_origin() -> None:
    response = client.options(
        "/ready",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Correlation-ID",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_exposes_correlation_id_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.api.health.get_settings",
        lambda: Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/rootcause_test",
        ),
    )
    monkeypatch.setattr(
        "app.services.health.verify_database_connectivity",
        lambda: True,
    )

    response = client.get(
        "/ready",
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    exposed = response.headers.get("access-control-expose-headers", "")
    assert "X-Correlation-ID" in exposed


def test_cors_blocks_unlisted_origin() -> None:
    response = client.get(
        "/health",
        headers={"Origin": "https://untrusted.example.com"},
    )
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_unknown_route_returns_standardized_error_with_correlation_id() -> None:
    response = client.get(
        "/does-not-exist",
        headers={"X-Correlation-ID": "test-404-id"},
    )
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "HTTP_404",
            "message": "Not Found",
            "correlation_id": "test-404-id",
        }
    }
    assert response.headers.get("X-Correlation-ID") == "test-404-id"
