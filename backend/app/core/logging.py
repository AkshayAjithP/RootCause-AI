"""Application logging configuration and correlation ID context."""

from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
import sys

from app.core.config import Settings

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

_SENSITIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)[^@\s]+(@)", re.IGNORECASE),
        r"\1***\2",
    ),
    (
        re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
        r"\1***",
    ),
    (
        re.compile(
            r"((?:api[_-]?key|password|secret|token)\s*[=:]\s*)([^\s,;]+)",
            re.IGNORECASE,
        ),
        r"\1***",
    ),
)


def redact_sensitive_text(text: str) -> str:
    """Mask common credential and token patterns in log text."""
    redacted = text
    for pattern, replacement in _SENSITIVE_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


class CorrelationIdFilter(logging.Filter):
    """Attach the active request correlation ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_ctx.get()
        return True


class SensitiveDataFilter(logging.Filter):
    """Redact common credential patterns from formatted log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


class JsonLogFormatter(logging.Formatter):
    """Dependency-free structured JSON formatter compatible with Cloud Logging."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", correlation_id_ctx.get()),
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(payload, default=str)


def resolve_log_level(settings: Settings) -> int:
    """Determine the effective log level from DEBUG and LOG_LEVEL settings."""
    if settings.LOG_LEVEL is not None:
        return getattr(logging, settings.LOG_LEVEL)
    return logging.DEBUG if settings.DEBUG else logging.INFO


def configure_logging(settings: Settings) -> None:
    """Configure root and application loggers with text or JSON output."""
    level = resolve_log_level(settings)
    if settings.effective_log_format == "json":
        formatter: logging.Formatter = JsonLogFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | [%(correlation_id)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(formatter)
    handler.addFilter(CorrelationIdFilter())
    handler.addFilter(SensitiveDataFilter())

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
        uv_logger.setLevel(level)

    # Ensure startup logger remains enabled even if Alembic fileConfig ran earlier
    logging.getLogger("app.startup").disabled = False

    # Silence uvicorn's raw access logger in favor of RequestContextMiddleware
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    access_logger.disabled = True
