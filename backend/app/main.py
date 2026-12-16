"""FastAPI application entry point."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, resolve_log_level
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger("app.startup")


OPENAPI_TAGS = [
    {
        "name": "System",
        "description": "Service identity and baseline status endpoints.",
    },
    {
        "name": "Health",
        "description": "Liveness (`GET /health`) and readiness (`GET /ready`) probes.",
    },
    {
        "name": "Authentication",
        "description": "Session authentication, token rotation, and password management.",
    },
    {
        "name": "Workspaces",
        "description": "Workspace isolation, memberships, and invitations.",
    },
    {
        "name": "Platform Administration",
        "description": "Super Admin user, workspace lifecycle, and platform audit endpoints.",
    },
    {
        "name": "Data Imports",
        "description": "Workspace-scoped financial file uploads and import batch history.",
    },
]


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings)

    docs_enabled = settings.enable_docs
    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=settings.APP_DESCRIPTION,
        debug=settings.DEBUG,
        openapi_tags=OPENAPI_TAGS,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    logger.info(
        "Application configured (name=%s env=%s log_level=%s log_format=%s docs_enabled=%s db_configured=%s cors_origins=%d)",
        settings.APP_NAME,
        settings.APP_ENV,
        logging.getLevelName(resolve_log_level(settings)),
        settings.effective_log_format,
        docs_enabled,
        settings.DATABASE_URL is not None,
        len(settings.CORS_ORIGINS),
    )

    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID"],
    )
    application.add_middleware(RequestContextMiddleware)

    application.include_router(api_router)
    return application


app = create_app()
