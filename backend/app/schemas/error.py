"""Standardized API error response schemas."""

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """Field-level or contextual detail for an API error."""

    field: str | None = None
    message: str
    type: str | None = None


class ErrorBody(BaseModel):
    """Structured error body returned by all error handlers."""

    code: str
    message: str
    correlation_id: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    """Top-level JSON envelope for API error responses."""

    error: ErrorBody
