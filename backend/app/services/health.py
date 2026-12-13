"""Modular health and readiness check services."""

from collections.abc import Callable

from app.core.config import Settings
from app.schemas.system import ComponentStatus, HealthResponse, ReadinessResponse

ReadinessCheck = Callable[[Settings], ComponentStatus]


def _check_application(_settings: Settings) -> ComponentStatus:
    """Verify the application process and configuration are loaded."""
    return ComponentStatus(status="ready")


# Register additional subsystem checks (e.g., database, external services) here
READINESS_CHECKS: dict[str, ReadinessCheck] = {
    "application": _check_application,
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
