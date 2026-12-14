"""Modular health and readiness check services."""

import logging
from collections.abc import Callable

from app.core.config import Settings
from app.db.engine import verify_database_connectivity
from app.schemas.system import ComponentStatus, HealthResponse, ReadinessResponse

logger = logging.getLogger("app.health")
ReadinessCheck = Callable[[Settings], ComponentStatus]


def _check_application(_settings: Settings) -> ComponentStatus:
    """Verify the application process and configuration are loaded."""
    return ComponentStatus(status="ready")


def _check_database(settings: Settings) -> ComponentStatus:
    """Verify PostgreSQL connectivity using the configured application engine."""
    if settings.DATABASE_URL is None:
        logger.warning("Database readiness check failed: DATABASE_URL is not configured.")
        return ComponentStatus(status="unavailable")
    try:
        is_connected = verify_database_connectivity()
        return ComponentStatus(status="ready" if is_connected else "unavailable")
    except Exception as exc:  # noqa: BLE001 — never return 200 or leak DB details on probe failure
        logger.warning("Database readiness check failed (%s).", type(exc).__name__)
        return ComponentStatus(status="unavailable")


# Register additional subsystem checks (e.g., external services) here
READINESS_CHECKS: dict[str, ReadinessCheck] = {
    "application": _check_application,
    "database": _check_database,
}


def get_liveness_status(settings: Settings) -> HealthResponse:
    """Return basic liveness status without external dependency calls."""
    return HealthResponse(
        name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        status="healthy",
    )


def get_readiness_status(settings: Settings) -> ReadinessResponse:
    """Run modular readiness checks and return aggregated service readiness."""
    checks = {name: check(settings) for name, check in READINESS_CHECKS.items()}
    all_ready = all(item.status == "ready" for item in checks.values())
    return ReadinessResponse(
        name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        status="ready" if all_ready else "not_ready",
        checks=checks,
    )
