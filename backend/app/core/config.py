"""Centralized, environment-based application configuration."""

import json
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnvironment = Literal["development", "staging", "production", "test"]
LogFormat = Literal["text", "json"]


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = Field(default="RootCause AI", min_length=1)
    APP_VERSION: str = Field(default="0.1.0", min_length=1)
    APP_DESCRIPTION: str = (
        "Backend API service for RootCause AI — financial controls, "
        "exception triage, and root-cause investigation platform."
    )
    APP_ENV: AppEnvironment = "development"
    DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    LOG_FORMAT: LogFormat | None = None
    ENABLE_DOCS: bool | None = None
    API_V1_PREFIX: str = "/api/v1"

    # CORS & Frontend Origin
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    # Database & LLM
    DATABASE_URL: SecretStr | None = None
    LLM_PROVIDER: str | None = None
    LLM_API_KEY: SecretStr | None = None
    LLM_MODEL: str | None = None

    # Security & Cookies
    JWT_SECRET_KEY: SecretStr | None = None
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=120)
    INVITATION_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    REFRESH_COOKIE_NAME: str = Field(default="rootcause_refresh_token", min_length=1)
    REFRESH_COOKIE_PATH: str = "/api/v1/auth"
    COOKIE_SECURE: bool | None = None
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    # In-memory Rate Limiting (per-process; see app/core/rate_limit.py)
    RATE_LIMIT_ENABLED: bool = True
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=10, ge=1, le=1000)
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    FORGOT_PASSWORD_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=1000)
    FORGOT_PASSWORD_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)

    # Private File Storage & Financial Import Uploads
    STORAGE_PROVIDER: Literal["local", "gcs"] = "local"
    LOCAL_STORAGE_ROOT: str = "./var/uploads"
    GCS_BUCKET_NAME: str | None = None
    GCS_KEY_PREFIX: str = ""
    MAX_UPLOAD_FILE_SIZE_BYTES: int = Field(
        default=20 * 1024 * 1024,
        ge=1024,
        le=50 * 1024 * 1024,
    )
    MAX_UPLOAD_BATCH_SIZE_BYTES: int = Field(
        default=50 * 1024 * 1024,
        ge=1024,
        le=100 * 1024 * 1024,
    )
    MAX_UPLOAD_FILES_PER_BATCH: int = Field(default=10, ge=1, le=25)

    # File Parsing & Preview Limits (WP-03)
    MAX_PARSE_ROWS: int = Field(default=100_000, ge=100, le=500_000)
    MAX_PARSE_PREVIEW_ROWS: int = Field(default=50, ge=5, le=200)
    MAX_PARSE_COLUMNS: int = Field(default=200, ge=10, le=1000)
    HEADER_SCAN_ROWS: int = Field(default=25, ge=5, le=100)

    @property
    def cookie_secure(self) -> bool:
        """Resolve effective Secure flag for cookies."""
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return self.APP_ENV in ("staging", "production")

    @property
    def effective_log_format(self) -> LogFormat:
        """Resolve effective log format (JSON in staging/production by default)."""
        if self.LOG_FORMAT is not None:
            return self.LOG_FORMAT
        return "json" if self.APP_ENV in ("staging", "production") else "text"

    @property
    def enable_docs(self) -> bool:
        """Resolve whether OpenAPI docs routes should be exposed."""
        if self.ENABLE_DOCS is not None:
            return self.ENABLE_DOCS
        return self.APP_ENV != "production"

    @field_validator("APP_NAME", "APP_VERSION")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty or whitespace")
        return stripped

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'")
        if len(stripped) > 1 and stripped.endswith("/"):
            raise ValueError("API_V1_PREFIX must not end with '/'")
        return stripped

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a comma-separated string or list")

    @field_validator("CORS_ORIGINS")
    @classmethod
    def validate_cors_origins(cls, origins: list[str]) -> list[str]:
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one origin")
        for origin in origins:
            if origin != "*" and not origin.startswith(("http://", "https://")):
                raise ValueError(
                    f"Invalid CORS origin '{origin}': must start with http:// or https://"
                )
        return origins

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        scheme = raw.split("://", 1)[0].lower() if "://" in raw else ""
        if scheme not in ("postgresql", "postgresql+psycopg", "postgresql+psycopg2"):
            raise ValueError(
                "DATABASE_URL must use a supported synchronous PostgreSQL driver "
                "('postgresql://', 'postgresql+psycopg://', or 'postgresql+psycopg2://')"
            )
        parsed = urlparse(raw)
        if not parsed.hostname:
            raise ValueError("DATABASE_URL must include a valid database hostname")
        return SecretStr(raw)

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_jwt_secret_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        return SecretStr(raw)

    @field_validator("FRONTEND_BASE_URL")
    @classmethod
    def validate_frontend_base_url(cls, value: str) -> str:
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("http://", "https://")):
            raise ValueError(
                "FRONTEND_BASE_URL must start with 'http://' or 'https://'"
            )
        return stripped

    @field_validator("GCS_BUCKET_NAME")
    @classmethod
    def validate_gcs_bucket_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("LOCAL_STORAGE_ROOT")
    @classmethod
    def validate_local_storage_root(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("LOCAL_STORAGE_ROOT must not be empty")
        return stripped

    @model_validator(mode="after")
    def validate_environment_rules(self) -> "Settings":
        if self.MAX_UPLOAD_BATCH_SIZE_BYTES < self.MAX_UPLOAD_FILE_SIZE_BYTES:
            raise ValueError(
                "MAX_UPLOAD_BATCH_SIZE_BYTES must be >= MAX_UPLOAD_FILE_SIZE_BYTES"
            )
        if self.STORAGE_PROVIDER == "gcs" and not self.GCS_BUCKET_NAME:
            raise ValueError(
                "GCS_BUCKET_NAME is required when STORAGE_PROVIDER is 'gcs'"
            )
        if self.COOKIE_SAMESITE == "none" and not self.cookie_secure:
            raise ValueError(
                "COOKIE_SECURE must be True when COOKIE_SAMESITE is 'none'"
            )
        if self.APP_ENV in ("production", "staging"):
            if self.DEBUG:
                raise ValueError(
                    f"DEBUG must be False when APP_ENV is '{self.APP_ENV}'"
                )
            if self.DATABASE_URL is None:
                raise ValueError(
                    f"DATABASE_URL is required when APP_ENV is '{self.APP_ENV}'"
                )
            if self.JWT_SECRET_KEY is None:
                raise ValueError(
                    f"JWT_SECRET_KEY is required when APP_ENV is '{self.APP_ENV}'"
                )
            if len(self.JWT_SECRET_KEY.get_secret_value()) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be at least 32 characters in production and staging"
                )
            if "CORS_ORIGINS" not in self.model_fields_set:
                raise ValueError(
                    f"CORS_ORIGINS must be explicitly configured when APP_ENV is '{self.APP_ENV}'"
                )
            if "*" in self.CORS_ORIGINS:
                raise ValueError(
                    f"Wildcard '*' is not permitted in CORS_ORIGINS when APP_ENV is '{self.APP_ENV}'"
                )
            for origin in self.CORS_ORIGINS:
                if not origin.startswith("https://"):
                    raise ValueError(
                        f"CORS_ORIGINS must use HTTPS in {self.APP_ENV}: '{origin}'"
                    )
            if "FRONTEND_BASE_URL" not in self.model_fields_set:
                raise ValueError(
                    f"FRONTEND_BASE_URL must be explicitly configured when APP_ENV is '{self.APP_ENV}'"
                )
            if not self.FRONTEND_BASE_URL.startswith("https://"):
                raise ValueError(
                    f"FRONTEND_BASE_URL must use HTTPS when APP_ENV is '{self.APP_ENV}'"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings, raising a clear error if invalid."""
    try:
        return Settings()
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in err['loc']) or 'config'}: {err['msg']}"
            for err in exc.errors()
        )
        raise RuntimeError(f"Invalid backend configuration: {details}") from exc
