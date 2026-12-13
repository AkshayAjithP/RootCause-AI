"""Health and readiness probe endpoints."""

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.schemas.error import ErrorResponse
from app.schemas.system import HealthResponse, ReadinessResponse
from app.services.health import get_liveness_status, get_readiness_status

router = APIRouter(tags=["Health"])

STANDARD_ERROR_RESPONSES = {
    500: {
        "model": ErrorResponse,
        "description": "Unexpected internal server error.",
    }
}


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application Liveness Check",
    description=(
        "Reports whether the RootCause AI API process is running and able to "
        "handle HTTP requests."
    ),
    responses=STANDARD_ERROR_RESPONSES,
)
def health_check() -> HealthResponse:
    """Return basic application liveness status."""
    settings = get_settings()
    return get_liveness_status(settings)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Application Readiness Check",
    description=(
        "Reports whether the application is ready to accept traffic. Runs "
        "modular subsystem checks without exposing sensitive configuration."
    ),
    responses={
        **STANDARD_ERROR_RESPONSES,
        503: {
            "model": ReadinessResponse,
            "description": "One or more required subsystems are not ready.",
        },
    },
)
def readiness_check() -> ReadinessResponse | JSONResponse:
    """Return aggregated readiness status across registered subsystem checks."""
    settings = get_settings()
    result = get_readiness_status(settings)
    if result.status != "ready":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=result.model_dump(),
        )
    return result
