"""Backend integration tests for health endpoints, CORS, and correlation IDs."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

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


def test_ready_endpoint() -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["application"]["status"] == "ready"
    assert response.headers.get("X-Correlation-ID")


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


def test_cors_exposes_correlation_id_header() -> None:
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
