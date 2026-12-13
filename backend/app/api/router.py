"""Central API router aggregating system, health, and versioned API routes."""

from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.system import router as system_router
from app.api.v1.router import api_v1_router
from app.core.config import get_settings

settings = get_settings()

api_router = APIRouter()
api_router.include_router(system_router)
api_router.include_router(health_router)
api_router.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)
