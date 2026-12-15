"""PostgreSQL integration tests for WP-06.3 auth endpoints and isolation deps."""

import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import (  # noqa: E402
    WorkspaceContext,
    get_current_active_user,
    get_workspace_context,
    require_super_admin,
    require_workspace_roles,
)
from app.api.v1.auth import get_email_sender  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    User,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)
from app.services.email_service import InMemoryEmailSender  # noqa: E402

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}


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


CSRF_HEADERS = {
    "Origin": "http://localhost:5173",
    "X-Requested-With": "RootCauseUI",
}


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
def db_session(pg_engine):
    SessionLocal = sessionmaker(bind=pg_engine, autocommit=False, autoflush=False)
    session: Session = SessionLocal()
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


@pytest.fixture()
def email_spy() -> InMemoryEmailSender:
    return InMemoryEmailSender()


@pytest.fixture()
def client(
    pg_engine, email_spy: InMemoryEmailSender, monkeypatch: pytest.MonkeyPatch
):
    rate_limiter.reset()
    if not os.environ.get("JWT_SECRET_KEY"):
        monkeypatch.setenv(
            "JWT_SECRET_KEY",
            "wp06-deterministic-test-jwt-secret-key-32chars-min",
        )
    get_settings.cache_clear()
    app = create_app()
    SessionLocal = sessionmaker(bind=pg_engine, autocommit=False, autoflush=False)

    def _override_get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    # Temporary test-only routes to exercise WP-06.3 isolation dependencies
    probe_router = APIRouter(prefix="/_probe")

    @probe_router.get("/active-only")
    def probe_active(principal=Depends(get_current_active_user)):
        return {"user_id": str(principal.user.id)}

    @probe_router.get("/ws-header")
    def probe_ws_header(ctx: WorkspaceContext = Depends(get_workspace_context)):
        return {"workspace_id": str(ctx.workspace.id), "role": ctx.membership.role}

    @probe_router.get("/ws/{workspace_id}/data")
    def probe_ws_path(ctx: WorkspaceContext = Depends(get_workspace_context)):
        return {"workspace_id": str(ctx.workspace.id), "role": ctx.membership.role}

    @probe_router.get("/ws/{workspace_id}/admin-only")
    def probe_ws_admin(
        ctx: WorkspaceContext = Depends(
            require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
        ),
    ):
        return {"workspace_id": str(ctx.workspace.id)}

    @probe_router.get("/platform-admin")
    def probe_super_admin(principal=Depends(require_super_admin)):
        return {"super_admin_id": str(principal.user.id)}

    app.include_router(probe_router)
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_email_sender] = lambda: email_spy

    with TestClient(app) as test_client:
        yield test_client

    rate_limiter.reset()


def _seed_user(
    db: Session,
    *,
    username: str = "analyst1",
    email: str = "analyst1@example.com",
    password: str = "ValidPass#2026!",
    is_active: bool = True,
    is_super_admin: bool = False,
    must_change_password: bool = False,
) -> User:
    user = User(
        username=username,
        email=email,
        full_name=f"User {username}",
        password_hash=hash_password(password),
        is_active=is_active,
        is_super_admin=is_super_admin,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# 1. Successful login (username and email)
def test_login_with_username_and_email(client: TestClient, db_session: Session) -> None:
    _seed_user(db_session, username="jdoe", email="jdoe@example.com", password="SecretPass#1")

    res_user = client.post(
        "/api/v1/auth/login",
        json={"identifier": "jdoe", "password": "SecretPass#1"},
    )
    assert res_user.status_code == 200
    body = res_user.json()
    assert body["token_type"] == "bearer"
    assert body["must_change_password"] is False
    assert body["user"]["username"] == "jdoe"
    assert "password_hash" not in body["user"]
    assert "refresh_token" not in body

    res_email = client.post(
        "/api/v1/auth/login",
        json={"identifier": "JDOE@EXAMPLE.COM", "password": "SecretPass#1"},
    )
    assert res_email.status_code == 200


# 2. Uniform 401 on invalid username or wrong password
def test_invalid_credentials_return_uniform_401(
    client: TestClient, db_session: Session
) -> None:
    _seed_user(db_session, username="u1", email="u1@example.com", password="RightPass#1")

    r_unknown = client.post(
        "/api/v1/auth/login",
        json={"identifier": "nonexistent", "password": "RightPass#1"},
    )
    r_wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"identifier": "u1", "password": "WrongPass#1"},
    )
    assert r_unknown.status_code == 401
    assert r_wrong_pw.status_code == 401
    assert r_unknown.json()["error"]["code"] == r_wrong_pw.json()["error"]["code"]
    assert r_unknown.json()["error"]["message"] == r_wrong_pw.json()["error"]["message"]


# 3. No public registration endpoint
def test_no_public_registration_endpoint(client: TestClient) -> None:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": "new@example.com", "password": "Password#123"},
    )
    assert res.status_code in (404, 405)


# 4, 5, 6, 7. Bearer auth, expired/tampered JWT, revoked session, inactive user
def test_access_token_session_and_user_validation(
    client: TestClient, db_session: Session
) -> None:
    user = _seed_user(db_session, username="tokuser", email="tok@example.com", password="Pass#12345")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "tokuser", "password": "Pass#12345"},
    )
    token = login_res.json()["access_token"]

    # Valid token on /me
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["user"]["username"] == "tokuser"

    # Tampered token
    tampered = token.rsplit(".", 1)[0] + ".bad_sig"
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code
        == 401
    )

    # Expired token
    expired = create_access_token(
        user.id,
        user.id,
        settings=get_settings(),
        expires_delta=timedelta(seconds=-5),
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )

    # Inactive user rejected
    user.is_active = False
    db_session.commit()
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )
    user.is_active = True
    db_session.commit()

    # Revoked session rejected
    client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}", **CSRF_HEADERS},
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )


# 8 & 9. Mandatory first-login password change
def test_first_login_password_change_enforcement_and_completion(
    client: TestClient, db_session: Session
) -> None:
    _seed_user(
        db_session,
        username="firstlogin",
        email="first@example.com",
        password="TempPass#2026!",
        must_change_password=True,
    )

    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "firstlogin", "password": "TempPass#2026!"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["must_change_password"] is True
    token = login_res.json()["access_token"]

    # /me is allowed
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )

    # Protected routes using get_current_active_user are blocked with 403 PASSWORD_CHANGE_REQUIRED
    blocked = client.get("/_probe/active-only", headers={"Authorization": f"Bearer {token}"})
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"

    # Change password succeeds, clears cookie, and revokes old session
    cp_res = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "TempPass#2026!",
            "new_password": "BrandNewPass#2026!",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert cp_res.status_code == 200
    assert "Max-Age=0" in cp_res.headers.get("set-cookie", "")

    # Old token is now revoked
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )

    # Fresh sign-in with new password has must_change_password=False and can access active routes
    relogin = client.post(
        "/api/v1/auth/login",
        json={"identifier": "firstlogin", "password": "BrandNewPass#2026!"},
    )
    assert relogin.status_code == 200
    assert relogin.json()["must_change_password"] is False
    new_token = relogin.json()["access_token"]
    assert (
        client.get("/_probe/active-only", headers={"Authorization": f"Bearer {new_token}"}).status_code
        == 200
    )


# 10, 11, 15, 16. Refresh rotation, reuse detection, cookie attributes & CSRF validation
def test_refresh_cookie_rotation_reuse_and_csrf(
    client: TestClient, db_session: Session
) -> None:
    _seed_user(db_session, username="rotuser", email="rot@example.com", password="RotPass#2026!")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "rotuser", "password": "RotPass#2026!"},
    )
    set_cookie = login_res.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    assert "SameSite=lax" in set_cookie
    first_cookie = client.cookies.get("rootcause_refresh_token")
    assert first_cookie

    # Missing CSRF header rejected
    assert (
        client.post("/api/v1/auth/refresh", headers={"Origin": "http://localhost:5173"}).status_code
        == 403
    )
    # Missing Origin rejected
    assert (
        client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "RootCauseUI"}).status_code
        == 403
    )
    # Untrusted Origin rejected
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "https://evil.example.com", "X-Requested-With": "RootCauseUI"},
        ).status_code
        == 403
    )

    # Valid refresh rotates cookie
    refresh_res = client.post("/api/v1/auth/refresh", headers=CSRF_HEADERS)
    assert refresh_res.status_code == 200
    second_cookie = client.cookies.get("rootcause_refresh_token")
    assert second_cookie and second_cookie != first_cookie

    # Replaying first_cookie triggers reuse detection and revokes second_cookie too
    replay_res = client.post(
        "/api/v1/auth/refresh",
        headers=CSRF_HEADERS,
        cookies={"rootcause_refresh_token": first_cookie},
    )
    assert replay_res.status_code == 401

    after_revocation = client.post(
        "/api/v1/auth/refresh",
        headers=CSRF_HEADERS,
        cookies={"rootcause_refresh_token": second_cookie},
    )
    assert after_revocation.status_code == 401


# 12. Logout with expired access token & logout-all
def test_logout_with_expired_access_token_and_logout_all(
    client: TestClient, db_session: Session
) -> None:
    user = _seed_user(
        db_session,
        username="logoutuser",
        email="logout@example.com",
        password="LogoutPass#1!",
        must_change_password=True,
    )
    client.post(
        "/api/v1/auth/login",
        json={"identifier": "logoutuser", "password": "LogoutPass#1!"},
    )
    expired_jwt = create_access_token(
        user.id,
        user.id,
        settings=get_settings(),
        expires_delta=timedelta(minutes=-5),
    )

    # Logout must still succeed and revoke session via refresh cookie even with expired access JWT
    logout_res = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {expired_jwt}", **CSRF_HEADERS},
    )
    assert logout_res.status_code == 200
    assert "Max-Age=0" in logout_res.headers.get("set-cookie", "")

    # Login again and test logout-all (allowed even with must_change_password=True)
    login2 = client.post(
        "/api/v1/auth/login",
        json={"identifier": "logoutuser", "password": "LogoutPass#1!"},
    )
    tok2 = login2.json()["access_token"]
    all_res = client.post(
        "/api/v1/auth/logout-all",
        headers={"Authorization": f"Bearer {tok2}"},
    )
    assert all_res.status_code == 200
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code
        == 401
    )


# 13 & 14. Forgot-password enumeration protection & reset-password completion
def test_forgot_password_and_reset_password(
    client: TestClient, db_session: Session, email_spy: InMemoryEmailSender
) -> None:
    user = _seed_user(db_session, username="resetu", email="resetu@example.com", password="OldPass#123!")

    r_missing = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    r_real = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r_missing.status_code == 200
    assert r_real.status_code == 200
    assert r_missing.json() == r_real.json()
    assert len(email_spy.sent_messages) == 1

    raw_token = email_spy.sent_messages[0].action_url.split("token=")[-1]
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "ResetNewPass#99!"},
    )
    assert reset_res.status_code == 200

    relogin = client.post(
        "/api/v1/auth/login",
        json={"identifier": "resetu", "password": "ResetNewPass#99!"},
    )
    assert relogin.status_code == 200


# 17, 18, 19, 20. Workspace context, Super Admin denial, role enforcement, mismatch rejection
def test_workspace_isolation_super_admin_denial_and_roles(
    client: TestClient, db_session: Session
) -> None:
    super_admin = _seed_user(
        db_session,
        username="superadmin",
        email="super@example.com",
        password="SuperPass#2026!",
        is_super_admin=True,
    )
    analyst = _seed_user(
        db_session,
        username="ws_analyst",
        email="analyst@example.com",
        password="AnalystPass#2026!",
    )
    ws_a = Workspace(name="Workspace A", slug="ws-a", created_by_user_id=super_admin.id)
    ws_b = Workspace(name="Workspace B", slug="ws-b", created_by_user_id=super_admin.id)
    db_session.add_all([ws_a, ws_b])
    db_session.flush()

    db_session.add(
        WorkspaceMembership(
            workspace_id=ws_a.id,
            user_id=analyst.id,
            role=WorkspaceRole.ANALYST,
        )
    )
    db_session.commit()

    sa_token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "superadmin", "password": "SuperPass#2026!"},
    ).json()["access_token"]
    an_token = client.post(
        "/api/v1/auth/login",
        json={"identifier": "ws_analyst", "password": "AnalystPass#2026!"},
    ).json()["access_token"]

    # Super Admin can access platform-admin route
    assert (
        client.get("/_probe/platform-admin", headers={"Authorization": f"Bearer {sa_token}"}).status_code
        == 200
    )
    # Analyst cannot access platform-admin route
    assert (
        client.get("/_probe/platform-admin", headers={"Authorization": f"Bearer {an_token}"}).status_code
        == 403
    )

    # Super Admin WITHOUT explicit membership is DENIED workspace access (403 WORKSPACE_ACCESS_DENIED)
    sa_ws_res = client.get(
        f"/_probe/ws/{ws_a.id}/data",
        headers={"Authorization": f"Bearer {sa_token}"},
    )
    assert sa_ws_res.status_code == 403
    assert sa_ws_res.json()["error"]["code"] == "WORKSPACE_ACCESS_DENIED"

    # Analyst CAN access Workspace A via header or path
    assert (
        client.get(
            "/_probe/ws-header",
            headers={"Authorization": f"Bearer {an_token}", "X-Workspace-ID": str(ws_a.id)},
        ).status_code
        == 200
    )
    # Analyst CANNOT access Workspace B
    assert (
        client.get(
            f"/_probe/ws/{ws_b.id}/data",
            headers={"Authorization": f"Bearer {an_token}"},
        ).status_code
        == 403
    )
    # Analyst CANNOT access Workspace Admin-only route in Workspace A
    assert (
        client.get(
            f"/_probe/ws/{ws_a.id}/admin-only",
            headers={"Authorization": f"Bearer {an_token}"},
        ).status_code
        == 403
    )
    # Conflicting path and X-Workspace-ID header rejected (400)
    mismatch = client.get(
        f"/_probe/ws/{ws_a.id}/data",
        headers={"Authorization": f"Bearer {an_token}", "X-Workspace-ID": str(ws_b.id)},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "WORKSPACE_ID_MISMATCH"


# 21. Existing health and readiness endpoints remain unaffected
def test_health_and_readiness_unaffected(client: TestClient) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


# 22. Coverage closure: login rate limiting (429 RATE_LIMIT_EXCEEDED)
def test_login_rate_limiting_returns_429(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_user(db_session, username="rl_user", email="rl@example.com", password="ValidPass#1")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    try:
        for _ in range(2):
            res = client.post(
                "/api/v1/auth/login",
                json={"identifier": "rl_user", "password": "WrongPassword"},
            )
            assert res.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"identifier": "rl_user", "password": "ValidPass#1"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        monkeypatch.delenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", raising=False)
        monkeypatch.delenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", raising=False)
        get_settings.cache_clear()


# 23. Coverage closure: forgot-password rate limiting (429 RATE_LIMIT_EXCEEDED)
def test_forgot_password_rate_limiting_returns_429(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FORGOT_PASSWORD_RATE_LIMIT_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("FORGOT_PASSWORD_RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    try:
        for _ in range(2):
            res = client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "nobody@example.com"},
            )
            assert res.status_code == 200

        blocked = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "nobody@example.com"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        monkeypatch.delenv("FORGOT_PASSWORD_RATE_LIMIT_MAX_ATTEMPTS", raising=False)
        monkeypatch.delenv("FORGOT_PASSWORD_RATE_LIMIT_WINDOW_SECONDS", raising=False)
        get_settings.cache_clear()


# 24. Coverage closure: Origin: null and malformed Origin rejected on cookie endpoints
def test_cookie_endpoints_reject_null_and_malformed_origin(
    client: TestClient,
    db_session: Session,
) -> None:
    _seed_user(db_session, username="orig_user", email="orig@example.com", password="OrigPass#1")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": "orig_user", "password": "OrigPass#1"},
    )
    assert login_res.status_code == 200

    for endpoint in ("/api/v1/auth/refresh", "/api/v1/auth/logout"):
        for bad_origin in ("null", "not-a-valid-origin", "http://localhost:5173/path"):
            res = client.post(
                endpoint,
                headers={"Origin": bad_origin, "X-Requested-With": "RootCauseUI"},
            )
            assert res.status_code == 403
            assert res.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"


# 25. Coverage closure: inactive user cannot log in (uniform 401)
def test_inactive_user_login_returns_uniform_401(
    client: TestClient,
    db_session: Session,
) -> None:
    _seed_user(
        db_session,
        username="inactive_u",
        email="inactive@example.com",
        password="InactivePass#1!",
        is_active=False,
    )

    r_inactive = client.post(
        "/api/v1/auth/login",
        json={"identifier": "inactive_u", "password": "InactivePass#1!"},
    )
    r_unknown = client.post(
        "/api/v1/auth/login",
        json={"identifier": "missing_user", "password": "InactivePass#1!"},
    )
    assert r_inactive.status_code == 401
    assert r_unknown.status_code == 401
    assert r_inactive.json()["error"]["code"] == r_unknown.json()["error"]["code"]
    assert r_inactive.json()["error"]["message"] == r_unknown.json()["error"]["message"]


# 26. Coverage closure: missing Authorization header returns 401
def test_missing_authorization_header_returns_401(client: TestClient) -> None:
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"
