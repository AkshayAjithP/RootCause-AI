"""System-level HTTP endpoints."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.error import ErrorResponse
from app.schemas.system import RootStatusResponse

router = APIRouter(tags=["System"])


@router.get(
    "/",
    response_model=RootStatusResponse,
    summary="Service Root Status",
    description="Returns the service name and basic operational status.",
    responses={
        500: {
            "model": ErrorResponse,
            "description": "Unexpected internal server error.",
        }
    },
)
def read_root() -> RootStatusResponse:
    """Return service name and operational status."""
    settings = get_settings()
    return RootStatusResponse(
        name=settings.APP_NAME,
        status="ok",
    )
