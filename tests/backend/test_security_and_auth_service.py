"""PostgreSQL tests for WP-06.2 security core, sessions, and AuthService."""

import io
import logging
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import jwt
import pytest
from alembic.config import Config
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pydantic import ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.core.exceptions import BadRequestException, UnauthorizedException  # noqa: E402
from app.core.security import (  # noqa: E402
    create_access_token,
    decode_access_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import (  # noqa: E402
    AuthSession,
    PasswordResetToken,
    SecurityAuditLog,
    User,
    utc_now,
)
from app.services.auth_service import AuthService  # noqa: E402
from app.services.email_service import DevLogEmailSender, InMemoryEmailSender  # noqa: E402

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}
TEST_JWT_SECRET = "wp06-deterministic-test-jwt-secret-key-32chars-min"


def _require_isolated_test_db_url() -> str:
    """Enforce an explicit allowlist of local test PostgreSQL URLs."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        pytest.skip("DATABASE_URL is not set; skipping PostgreSQL integration test.")
    try:
        parsed = make_url(raw)
    except ArgumentError:
        pytest.fail("Refusing to run tests with malformed DATABASE_URL.")

    if parsed.drivername not in _ALLOWED_SCHEMES:
        pytest.fail(
            f"Refusing to run tests with unsupported scheme '{parsed.drivername}'."
        )
    host = (parsed.host or "").lower()
    if host not in _ALLOWED_HOSTS:
        pytest.fail(f"Refusing to run destructive tests on non-local host '{host}'.")
    database = parsed.database or ""
    if database not in _ALLOWED_DATABASES:
        pytest.fail(
            f"Refusing to run destructive tests on unapproved database '{database}'."
        )
    return raw


def _make_test_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "APP_ENV": "test",
        "JWT_SECRET_KEY": TEST_JWT_SECRET,
        "ACCESS_TOKEN_EXPIRE_MINUTES": 15,
        "REFRESH_TOKEN_EXPIRE_DAYS": 7,
        "PASSWORD_RESET_TOKEN_EXPIRE_MINUTES": 30,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture(scope="module")
def pg_engine():
    db_url = _require_isolated_test_db_url()
    engine = create_engine(db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(pg_engine):
    return sessionmaker(bind=pg_engine, autocommit=False, autoflush=False)


@pytest.fixture()
def db_session(session_factory):
    session: Session = session_factory()
    try:
        session.execute(
            text(
                "TRUNCATE TABLE security_audit_logs, password_reset_tokens, "
                "auth_sessions, workspace_invitations, workspace_memberships, "
                "workspaces, users RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        yield session
    finally:
        session.rollback()
        session.close()


def _create_user(
    db: Session,
    *,
    username: str = "analyst1",
    email: str = "analyst1@example.com",
    password: str = "InitialPass#2026!",
    is_active: bool = True,
    must_change_password: bool = True,
) -> User:
    user = User(
        username=username,
        email=email,
        full_name="Test Analyst",
        password_hash=hash_password(password),
        is_active=is_active,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# 1. Argon2id hashing and verification (including rehash on parameter upgrade)
def test_argon2id_hashing_and_rehash() -> None:
    plain = "S3cure!Passw0rd"
    hashed = hash_password(plain)
    assert hashed.startswith("$argon2id$")
    assert plain not in hashed

    ok, updated = verify_password(plain, hashed)
    assert ok is True
    assert updated is None

    # Simulate legacy/weaker Argon2id params triggering verify_and_update rehash
    legacy_hasher = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192, parallelism=1),))
    legacy_hash = legacy_hasher.hash(plain)
    ok_legacy, upgraded_hash = verify_password(plain, legacy_hash)
    assert ok_legacy is True
    assert upgraded_hash is not None
    assert upgraded_hash != legacy_hash


# 2. Incorrect password rejection
def test_incorrect_password_rejected(db_session: Session) -> None:
    _create_user(db_session, password="RightPassword#1")
    service = AuthService(settings=_make_test_settings())

    with pytest.raises(UnauthorizedException):
        service.login(db_session, identifier="ANALYST1", password="WrongPassword#1")


# 3. JWT creation and successful validation
def test_jwt_creation_and_validation() -> None:
    settings = _make_test_settings()
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    token = create_access_token(user_id, session_id, settings=settings)

    claims = decode_access_token(token, settings=settings)
    assert claims.user_id == user_id
    assert claims.session_id == session_id
    assert claims.expires_at > claims.issued_at


# 4. Expired JWT rejection
def test_expired_jwt_rejected() -> None:
    settings = _make_test_settings()
    token = create_access_token(
        uuid.uuid4(),
        uuid.uuid4(),
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(UnauthorizedException):
        decode_access_token(token, settings=settings)


# 5. Tampered JWT rejection
def test_tampered_jwt_rejected() -> None:
    settings = _make_test_settings()
    token = create_access_token(uuid.uuid4(), uuid.uuid4(), settings=settings)
    parts = token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.invalid_signature"
    with pytest.raises(UnauthorizedException):
        decode_access_token(tampered, settings=settings)

    other_settings = _make_test_settings(JWT_SECRET_KEY="different-secret-key-at-least-32-chars")
    with pytest.raises(UnauthorizedException):
        decode_access_token(token, settings=other_settings)


# 6. Invalid JWT token-type rejection
def test_invalid_jwt_token_type_rejected() -> None:
    settings = _make_test_settings()
    now = utc_now()
    bad_type_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "type": "refresh",
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(UnauthorizedException):
        decode_access_token(bad_type_token, settings=settings)


# 7. Refresh-token generation and hash-only storage
def test_refresh_token_stored_only_as_sha256_hash(db_session: Session) -> None:
    _create_user(db_session, password="MyPassword#123")
    service = AuthService(settings=_make_test_settings())

    issued = service.login(
        db_session, identifier="analyst1@example.com", password="MyPassword#123"
    )
    assert issued.refresh_token != issued.session.refresh_token_hash
    assert issued.session.refresh_token_hash == hash_token(issued.refresh_token)
    assert len(issued.session.refresh_token_hash) == 64


# 8. Refresh-token rotation
def test_refresh_token_rotation(db_session: Session) -> None:
    _create_user(db_session, password="MyPassword#123")
    service = AuthService(settings=_make_test_settings())

    login_tokens = service.login(
        db_session, identifier="analyst1", password="MyPassword#123"
    )
    rotated = service.refresh_session(
        db_session, raw_refresh_token=login_tokens.refresh_token
    )

    assert rotated.refresh_token != login_tokens.refresh_token
    assert rotated.session.id != login_tokens.session.id
    assert rotated.session.family_id == login_tokens.session.family_id

    old_record = db_session.get(AuthSession, login_tokens.session.id)
    assert old_record is not None
    assert old_record.rotated_at is not None
    assert old_record.revoked_at is not None


# 9. Reuse detection and complete session-family revocation
def test_refresh_reuse_detection_revokes_entire_family(db_session: Session) -> None:
    _create_user(db_session, password="MyPassword#123")
    service = AuthService(settings=_make_test_settings())

    t1 = service.login(db_session, identifier="analyst1", password="MyPassword#123")
    t2 = service.refresh_session(db_session, raw_refresh_token=t1.refresh_token)

    # Replay t1 (already rotated) -> must revoke t2's active session too
    with pytest.raises(UnauthorizedException):
        service.refresh_session(db_session, raw_refresh_token=t1.refresh_token)

    db_session.expire_all()
    active_sibling = db_session.get(AuthSession, t2.session.id)
    assert active_sibling is not None
    assert active_sibling.revoked_at is not None

    reuse_audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.event_type == "auth.refresh_reuse_detected"
        )
    )
    assert reuse_audit is not None


# 10. Individual session revocation
def test_individual_session_revocation(db_session: Session) -> None:
    user = _create_user(db_session, password="MyPassword#123")
    service = AuthService(settings=_make_test_settings())

    t1 = service.login(db_session, identifier="analyst1", password="MyPassword#123")
    t2 = service.login(db_session, identifier="analyst1", password="MyPassword#123")

    assert service.revoke_session(db_session, session_id=t1.session.id, actor_user_id=user.id) is True

    with pytest.raises(UnauthorizedException):
        service.refresh_session(db_session, raw_refresh_token=t1.refresh_token)

    # Sibling independent session t2 remains valid
    t2_next = service.refresh_session(db_session, raw_refresh_token=t2.refresh_token)
    assert t2_next.user.id == user.id


# 11. Logout-all service behaviour
def test_logout_all_revokes_all_user_sessions(db_session: Session) -> None:
    u1 = _create_user(db_session, username="u1", email="u1@example.com", password="Pw1#User")
    u2 = _create_user(db_session, username="u2", email="u2@example.com", password="Pw2#User")
    service = AuthService(settings=_make_test_settings())

    u1_s1 = service.login(db_session, identifier="u1", password="Pw1#User")
    u1_s2 = service.login(db_session, identifier="u1", password="Pw1#User")
    u2_s1 = service.login(db_session, identifier="u2", password="Pw2#User")

    revoked_count = service.revoke_all_sessions(db_session, user_id=u1.id)
    assert revoked_count == 2

    with pytest.raises(UnauthorizedException):
        service.refresh_session(db_session, raw_refresh_token=u1_s1.refresh_token)
    with pytest.raises(UnauthorizedException):
        service.refresh_session(db_session, raw_refresh_token=u1_s2.refresh_token)

    # Other user's session remains active
    u2_refreshed = service.refresh_session(db_session, raw_refresh_token=u2_s1.refresh_token)
    assert u2_refreshed.user.id == u2.id


# 12. Password-reset token expiry
def test_password_reset_token_expiry(db_session: Session) -> None:
    user = _create_user(db_session, password="OldPassword#1")
    expired_raw = "expired-reset-token-value"
    db_session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(expired_raw),
            expires_at=utc_now() - timedelta(minutes=1),
        )
    )
    db_session.commit()

    service = AuthService(settings=_make_test_settings())
    with pytest.raises(BadRequestException):
        service.confirm_password_reset(
            db_session, raw_token=expired_raw, new_password="NewPassword#2"
        )


# 13. Password-reset token single-use enforcement and session revocation
def test_password_reset_single_use_and_session_revocation(db_session: Session) -> None:
    user = _create_user(db_session, password="OldPassword#1")
    email_spy = InMemoryEmailSender()
    service = AuthService(settings=_make_test_settings(), email_sender=email_spy)

    active_session = service.login(db_session, identifier="analyst1", password="OldPassword#1")
    service.request_password_reset(db_session, email=user.email)

    assert len(email_spy.sent_messages) == 1
    raw_reset_token = email_spy.sent_messages[0].action_url.split("token=")[-1]

    service.confirm_password_reset(
        db_session, raw_token=raw_reset_token, new_password="NewPassword#99"
    )

    # Single-use: second attempt fails
    with pytest.raises(BadRequestException):
        service.confirm_password_reset(
            db_session, raw_token=raw_reset_token, new_password="AnotherPassword#99"
        )

    # Existing session was revoked
    with pytest.raises(UnauthorizedException):
        service.refresh_session(db_session, raw_refresh_token=active_session.refresh_token)

    # New password works and clears must_change_password
    logged_in = service.login(db_session, identifier="analyst1", password="NewPassword#99")
    assert logged_in.user.must_change_password is False


# 14. Secret masking and log-leakage checks
def test_secret_masking_and_no_log_leakage(db_session: Session) -> None:
    settings = _make_test_settings()
    assert TEST_JWT_SECRET not in repr(settings)

    with pytest.raises(ValidationError, match="at least 32 characters"):
        _make_test_settings(APP_ENV="production", JWT_SECRET_KEY="short-weak-key")

    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    email_logger = logging.getLogger("app.email")
    email_logger.addHandler(handler)
    email_logger.setLevel(logging.INFO)
    try:
        user = _create_user(db_session, password="SuperSecretPassword#1")
        service = AuthService(settings=settings, email_sender=DevLogEmailSender())
        service.request_password_reset(db_session, email=user.email)
        logs = log_stream.getvalue()
        assert "token=" not in logs
        assert "SuperSecretPassword#1" not in logs
    finally:
        email_logger.removeHandler(handler)


# 15. Concurrent refresh behaviour using real PostgreSQL row locking
def test_concurrent_refresh_serialization_with_postgresql_for_update(
    db_session: Session, session_factory
) -> None:
    _create_user(db_session, password="ConcurrentPass#1")
    service = AuthService(settings=_make_test_settings())
    initial = service.login(db_session, identifier="analyst1", password="ConcurrentPass#1")

    def attempt_refresh() -> str:
        thread_db = session_factory()
        try:
            thread_service = AuthService(settings=_make_test_settings())
            thread_service.refresh_session(
                thread_db, raw_refresh_token=initial.refresh_token
            )
            return "SUCCESS"
        except UnauthorizedException:
            return "REJECTED"
        finally:
            thread_db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt_refresh), pool.submit(attempt_refresh)]
        results = sorted(f.result() for f in futures)

    assert results == ["REJECTED", "SUCCESS"]

    # Reuse detection from the losing concurrent thread revoked the whole family
    db_session.expire_all()
    active_sessions = db_session.scalars(
        select(AuthSession).where(
            AuthSession.family_id == initial.session.family_id,
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    assert active_sessions == []
