"""Cryptographic primitives: Argon2id password hashing, SHA-256 tokens, and HS256 JWTs."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedException

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"

_password_hasher = PasswordHash((Argon2Hasher(),))


@dataclass(frozen=True)
class AccessTokenPayload:
    """Validated claims extracted from an access JWT."""

    user_id: uuid.UUID
    session_id: uuid.UUID
    issued_at: datetime
    expires_at: datetime


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> tuple[bool, str | None]:
    """Verify a password in constant time and return an updated hash if needed."""
    return _password_hasher.verify_and_update(plain_password, password_hash)


def generate_refresh_token() -> str:
    """Generate a cryptographically secure opaque refresh token."""
    return secrets.token_urlsafe(48)


def generate_reset_token() -> str:
    """Generate a cryptographically secure single-use password-reset token."""
    return secrets.token_urlsafe(32)


def generate_invitation_token() -> str:
    """Generate a cryptographically secure workspace invitation token."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of an opaque token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _resolve_jwt_secret(settings: Settings | None) -> str:
    active_settings = settings or get_settings()
    if active_settings.JWT_SECRET_KEY is None:
        raise RuntimeError(
            "JWT_SECRET_KEY is not configured. Set JWT_SECRET_KEY in backend/.env or environment."
        )
    secret = active_settings.JWT_SECRET_KEY.get_secret_value()
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY must not be empty.")
    return secret


def create_access_token(
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed HS256 JWT access token."""
    active_settings = settings or get_settings()
    secret = _resolve_jwt_secret(active_settings)
    now = datetime.now(timezone.utc)
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=active_settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    expires_at = now + lifetime

    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "type": ACCESS_TOKEN_TYPE,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(
    token: str,
    *,
    settings: Settings | None = None,
) -> AccessTokenPayload:
    """Validate signature, expiry, and claims of an HS256 access JWT."""
    secret = _resolve_jwt_secret(settings)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "sid", "iat", "exp", "type"]},
        )
    except InvalidTokenError as exc:
        raise UnauthorizedException("Access token is invalid or expired.") from exc

    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise UnauthorizedException("Invalid token type.")

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
        issued_at = datetime.fromtimestamp(int(payload["iat"]), tz=timezone.utc)
        expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    except (ValueError, TypeError, KeyError) as exc:
        raise UnauthorizedException("Access token claims are malformed.") from exc

    return AccessTokenPayload(
        user_id=user_id,
        session_id=session_id,
        issued_at=issued_at,
        expires_at=expires_at,
    )
