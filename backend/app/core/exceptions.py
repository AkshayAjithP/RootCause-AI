"""Centralized application exceptions and FastAPI exception handlers."""

import logging

from fastapi import FastAPI, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request

from app.core.logging import correlation_id_ctx
from app.core.middleware import CORRELATION_ID_HEADER
from app.schemas.error import ErrorBody, ErrorDetail, ErrorResponse

logger = logging.getLogger("app.errors")


class AppException(Exception):
    """Base application exception mapped to a structured JSON error response."""

    def __init__(
        self,
        message: str = "An application error occurred.",
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "APP_ERROR",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequestException(AppException):
    """Raised when a client request is malformed or violates request rules."""

    def __init__(
        self,
        message: str = "Bad request.",
        *,
        code: str = "BAD_REQUEST",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code=code,
            details=details,
        )


class NotFoundException(AppException):
    """Raised when a requested resource cannot be located."""

    def __init__(
        self,
        message: str = "Requested resource was not found.",
        *,
        code: str = "NOT_FOUND",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code=code,
            details=details,
        )


class ConflictException(AppException):
    """Raised when an operation conflicts with existing state."""

    def __init__(
        self,
        message: str = "Resource conflict.",
        *,
        code: str = "CONFLICT",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            code=code,
            details=details,
        )


class DatabaseUnavailableException(AppException):
    """Raised when database configuration or connectivity fails safely."""

    def __init__(
        self,
        message: str = "Database service is currently unavailable.",
        *,
        code: str = "DATABASE_UNAVAILABLE",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
            details=details,
        )


class UnauthorizedException(AppException):
    """Raised when authentication credentials or tokens are missing, invalid, or expired."""

    def __init__(
        self,
        message: str = "Authentication credentials are invalid or expired.",
        *,
        code: str = "UNAUTHORIZED",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code=code,
            details=details,
        )


class ForbiddenException(AppException):
    """Raised when an authenticated principal lacks permission for an action."""

    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        *,
        code: str = "FORBIDDEN",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code=code,
            details=details,
        )


class RateLimitException(AppException):
    """Raised when a client exceeds the configured request rate limit."""

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        *,
        code: str = "RATE_LIMIT_EXCEEDED",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code=code,
            details=details,
        )


def _get_correlation_id(request: Request) -> str:
    state_id = getattr(request.state, "correlation_id", None)
    if isinstance(state_id, str) and state_id:
        return state_id
    return correlation_id_ctx.get()


def _error_response(
    *,
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[ErrorDetail] | None = None,
) -> JSONResponse:
    correlation_id = _get_correlation_id(request)
    payload = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            correlation_id=correlation_id,
            details=details,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(exclude_none=True),
        headers={CORRELATION_ID_HEADER: correlation_id},
    )


async def app_exception_handler(
    request: Request, exc: AppException
) -> JSONResponse:
    logger.warning(
        "Handled application exception code=%s status=%s path=%s",
        exc.code,
        exc.status_code,
        request.url.path,
    )
    return _error_response(
        request=request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        ErrorDetail(
            field=".".join(str(part) for part in err.get("loc", ())) or None,
            message=str(err.get("msg", "Invalid value")),
            type=str(err.get("type")) if err.get("type") else None,
        )
        for err in exc.errors()
    ]
    logger.warning(
        "Request validation failed count=%d path=%s",
        len(details),
        request.url.path,
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="VALIDATION_ERROR",
        message="Request validation failed.",
        details=details,
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "HTTP error occurred."
    logger.warning(
        "HTTP exception status=%s path=%s",
        exc.status_code,
        request.url.path,
    )
    return _error_response(
        request=request,
        status_code=exc.status_code,
        code=f"HTTP_{exc.status_code}",
        message=message,
    )


async def unhandled_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    correlation_id = _get_correlation_id(request)
    token = correlation_id_ctx.set(correlation_id)
    try:
        logger.exception(
            "Unhandled server error on %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
        )
    finally:
        correlation_id_ctx.reset(token)

    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected internal server error occurred.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers on the FastAPI instance."""
    app.add_exception_handler(AppException, app_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
