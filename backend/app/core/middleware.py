"""HTTP request context and correlation ID middleware."""

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import correlation_id_ctx

CORRELATION_ID_HEADER = "X-Correlation-ID"
_SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")

logger = logging.getLogger("app.http")


def _resolve_correlation_id(request: Request) -> str:
    candidate = request.headers.get(CORRELATION_ID_HEADER) or request.headers.get(
        "X-Request-ID"
    )
    if candidate:
        trimmed = candidate.strip()
        if _SAFE_ID_PATTERN.match(trimmed):
            return trimmed
    return uuid.uuid4().hex


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a correlation ID to each request and log safe request metadata."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        correlation_id = _resolve_correlation_id(request)
        token = correlation_id_ctx.set(correlation_id)
        request.state.correlation_id = correlation_id

        start_time = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = (time.perf_counter() - start_time) * 1000
            correlation_id_ctx.reset(token)

        response.headers[CORRELATION_ID_HEADER] = correlation_id

        # Re-bind briefly so the access log line carries the correlation ID
        log_token = correlation_id_ctx.set(correlation_id)
        try:
            status_code = response.status_code
            client_host = request.client.host if request.client else "-"
            message = (
                f"{request.method} {request.url.path} -> {status_code} "
                f"({duration_ms:.2f}ms) client={client_host}"
            )
            if status_code >= 500:
                logger.error(message)
            elif status_code >= 400:
                logger.warning(message)
            else:
                logger.info(message)
        finally:
            correlation_id_ctx.reset(log_token)

        return response
