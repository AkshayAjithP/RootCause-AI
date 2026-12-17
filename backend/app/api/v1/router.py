"""Version 1 API router registry."""

from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.imports import router as imports_router
from app.api.v1.transactions import router as transactions_router
from app.api.v1.workspaces import router as workspaces_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(imports_router)
api_v1_router.include_router(transactions_router)
