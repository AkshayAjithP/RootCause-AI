"""PostgreSQL integration & concurrency tests for WP-06.4 APIs and RBAC."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import get_email_sender  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import hash_password, hash_token  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    SecurityAuditLog,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    WorkspaceRole,
    utc_now,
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


@pytest.fixture()
def email_spy() -> InMemoryEmailSender:
    return InMemoryEmailSender()


@pytest.fixture()
def client(
    session_factory,
    email_spy: InMemoryEmailSender,
    monkeypatch: pytest.MonkeyPatch,
):
    rate_limiter.reset()
    if not os.environ.get("JWT_SECRET_KEY"):
        monkeypatch.setenv(
            "JWT_SECRET_KEY",
            "wp06-deterministic-test-jwt-secret-key-32chars-min",
        )
    get_settings.cache_clear()
    app = create_app()

    def _override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_email_sender] = lambda: email_spy

    with TestClient(app) as test_client:
        yield test_client

    rate_limiter.reset()


def _login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_multi_tenant(db: Session):
    pw = "StrongPass#2026!"
    sa = User(
        username="superadmin",
        email="super@example.com",
        full_name="Super Admin",
        password_hash=hash_password(pw),
        is_super_admin=True,
        must_change_password=False,
    )
    ws_a_admin = User(
        username="wsa_admin",
        email="wsa_admin@example.com",
        full_name="WSA Admin",
        password_hash=hash_password(pw),
        must_change_password=False,
    )
    ws_a_analyst = User(
        username="wsa_analyst",
        email="wsa_analyst@example.com",
        full_name="WSA Analyst",
        password_hash=hash_password(pw),
        must_change_password=False,
    )
    ws_a_reviewer = User(
        username="wsa_reviewer",
        email="wsa_reviewer@example.com",
        full_name="WSA Reviewer",
        password_hash=hash_password(pw),
        must_change_password=False,
    )
    ws_b_admin = User(
        username="wsb_admin",
        email="wsb_admin@example.com",
        full_name="WSB Admin",
        password_hash=hash_password(pw),
        must_change_password=False,
    )
    db.add_all([sa, ws_a_admin, ws_a_analyst, ws_a_reviewer, ws_b_admin])
    db.flush()

    ws_a = Workspace(name="Workspace Alpha", slug="workspace-alpha", created_by_user_id=sa.id)
    ws_b = Workspace(name="Workspace Beta", slug="workspace-beta", created_by_user_id=sa.id)
    db.add_all([ws_a, ws_b])
    db.flush()

    m_a_admin = WorkspaceMembership(
        workspace_id=ws_a.id, user_id=ws_a_admin.id, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    m_a_analyst = WorkspaceMembership(
        workspace_id=ws_a.id, user_id=ws_a_analyst.id, role=WorkspaceRole.ANALYST
    )
    m_a_reviewer = WorkspaceMembership(
        workspace_id=ws_a.id, user_id=ws_a_reviewer.id, role=WorkspaceRole.REVIEWER
    )
    m_b_admin = WorkspaceMembership(
        workspace_id=ws_b.id, user_id=ws_b_admin.id, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    db.add_all([m_a_admin, m_a_analyst, m_a_reviewer, m_b_admin])
    db.commit()
    return {
        "pw": pw,
        "sa": sa,
        "ws_a_admin": ws_a_admin,
        "ws_a_analyst": ws_a_analyst,
        "ws_a_reviewer": ws_a_reviewer,
        "ws_b_admin": ws_b_admin,
        "ws_a": ws_a,
        "ws_b": ws_b,
        "m_a_admin": m_a_admin,
        "m_a_analyst": m_a_analyst,
        "m_a_reviewer": m_a_reviewer,
        "m_b_admin": m_b_admin,
    }


def test_workspace_listing_details_update_and_cross_workspace_denial(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])
    h_analyst = _login_headers(client, "wsa_analyst", seed["pw"])
    h_sa = _login_headers(client, "superadmin", seed["pw"])

    # 1. Listing returns only active memberships
    list_res = client.get("/api/v1/workspaces", headers=h_analyst)
    assert list_res.status_code == 200
    assert [w["slug"] for w in list_res.json()] == ["workspace-alpha"]

    # 2. Details require active membership; cross-workspace denied
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}", headers=h_analyst).status_code == 200
    assert client.get(f"/api/v1/workspaces/{seed['ws_b'].id}", headers=h_analyst).status_code == 403

    # 3. Super Admin without explicit membership cannot view workspace details or members
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}", headers=h_sa).status_code == 403
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_sa).status_code == 403

    # 4. Workspace name update requires Workspace Admin
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}",
            json={"name": "Blocked Rename"},
            headers=h_analyst,
        ).status_code
        == 403
    )
    ok_rename = client.patch(
        f"/api/v1/workspaces/{seed['ws_a'].id}",
        json={"name": "Workspace Alpha Updated"},
        headers=h_admin,
    )
    assert ok_rename.status_code == 200
    assert ok_rename.json()["name"] == "Workspace Alpha Updated"


def test_membership_rbac_escalation_and_last_admin_protection(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])
    h_analyst = _login_headers(client, "wsa_analyst", seed["pw"])
    h_reviewer = _login_headers(client, "wsa_reviewer", seed["pw"])

    # Analyst & Reviewer can list members, cannot modify memberships
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_analyst).status_code == 200
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_reviewer).status_code == 200

    for headers in (h_analyst, h_reviewer):
        assert (
            client.patch(
                f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_analyst'].id}",
                json={"role": "workspace_admin"},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_reviewer'].id}",
                headers=headers,
            ).status_code
            == 403
        )

    # Invalid role or extra privilege field (is_super_admin) rejected
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_analyst'].id}",
            json={"role": "super_admin"},
            headers=h_admin,
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_analyst'].id}",
            json={"role": "analyst", "is_super_admin": True},
            headers=h_admin,
        ).status_code
        == 422
    )

    # Last active Workspace Admin cannot be demoted or removed (409 LAST_ADMIN_REQUIRED)
    demote_last = client.patch(
        f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_admin'].id}",
        json={"role": "analyst"},
        headers=h_admin,
    )
    assert demote_last.status_code == 409
    assert demote_last.json()["error"]["code"] == "LAST_ADMIN_REQUIRED"

    delete_last = client.delete(
        f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_admin'].id}",
        headers=h_admin,
    )
    assert delete_last.status_code == 409
    assert delete_last.json()["error"]["code"] == "LAST_ADMIN_REQUIRED"


def test_concurrent_last_admin_protection_on_postgresql(
    client: TestClient, db_session: Session, session_factory
) -> None:
    seed = _seed_multi_tenant(db_session)
    # Promote ws_a_analyst to a second workspace_admin -> now 2 admins exist
    h_admin1 = _login_headers(client, "wsa_admin", seed["pw"])
    h_admin2 = _login_headers(client, "wsa_analyst", seed["pw"])
    promote = client.patch(
        f"/api/v1/workspaces/{seed['ws_a'].id}/members/{seed['m_a_analyst'].id}",
        json={"role": "workspace_admin"},
        headers=h_admin1,
    )
    assert promote.status_code == 200

    app = create_app()

    def _override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db

    def attempt_demote(member_id: str, headers: dict[str, str]) -> int:
        with TestClient(app) as tc:
            res = tc.patch(
                f"/api/v1/workspaces/{seed['ws_a'].id}/members/{member_id}",
                json={"role": "reviewer"},
                headers=headers,
            )
            return res.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(attempt_demote, str(seed["m_a_admin"].id), h_admin1)
        f2 = pool.submit(attempt_demote, str(seed["m_a_analyst"].id), h_admin2)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 409]

    db_session.expire_all()
    remaining_admins = db_session.scalars(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == seed["ws_a"].id,
            WorkspaceMembership.role == WorkspaceRole.WORKSPACE_ADMIN,
            WorkspaceMembership.is_active.is_(True),
        )
    ).all()
    assert len(remaining_admins) == 1


def test_invitation_lifecycle_resend_expiry_revocation_and_reactivation(
    client: TestClient, db_session: Session, email_spy: InMemoryEmailSender
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])
    h_analyst = _login_headers(client, "wsa_analyst", seed["pw"])
    h_wsb_admin = _login_headers(client, "wsb_admin", seed["pw"])

    # Only Workspace Admin can create invitations
    assert (
        client.post(
            f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
            json={"email": "wsb_admin@example.com", "role": "analyst"},
            headers=h_analyst,
        ).status_code
        == 403
    )

    # Create invitation for wsb_admin@example.com into Workspace A
    inv_res = client.post(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
        json={"email": "wsb_admin@example.com", "role": "analyst"},
        headers=h_admin,
    )
    assert inv_res.status_code == 201
    inv_id = inv_res.json()["id"]
    assert "token" not in inv_res.json()

    # Token is stored only as SHA-256 hash
    first_raw_token = email_spy.sent_messages[-1].action_url.split("token=")[-1]
    inv_row = db_session.get(WorkspaceInvitation, inv_id)
    assert inv_row is not None
    assert inv_row.token_hash == hash_token(first_raw_token)

    # Duplicate pending invitation rejected
    assert (
        client.post(
            f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
            json={"email": "wsb_admin@example.com", "role": "analyst"},
            headers=h_admin,
        ).status_code
        == 409
    )

    # Resend rotates token hash and invalidates first_raw_token
    resend_res = client.post(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations/{inv_id}/resend",
        headers=h_admin,
    )
    assert resend_res.status_code == 200
    second_raw_token = email_spy.sent_messages[-1].action_url.split("token=")[-1]
    assert second_raw_token != first_raw_token

    # Old token rejected
    assert (
        client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": first_raw_token},
            headers=h_wsb_admin,
        ).status_code
        == 400
    )

    # Wrong authenticated email rejected (403 INVITATION_EMAIL_MISMATCH)
    mismatch_accept = client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token": second_raw_token},
        headers=h_analyst,
    )
    assert mismatch_accept.status_code == 403
    assert mismatch_accept.json()["error"]["code"] == "INVITATION_EMAIL_MISMATCH"

    # Matching email accepts cleanly
    ok_accept = client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token": second_raw_token},
        headers=h_wsb_admin,
    )
    assert ok_accept.status_code == 200
    assert ok_accept.json()["role"] == "analyst"

    # Cannot resend accepted invitation
    assert (
        client.post(
            f"/api/v1/workspaces/{seed['ws_a'].id}/invitations/{inv_id}/resend",
            headers=h_admin,
        ).status_code
        == 409
    )

    # Remove wsb_admin from Workspace A, then re-invite -> reactivates existing row
    members = client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_admin).json()
    wsb_member = next(m for m in members if m["username"] == "wsb_admin")
    assert (
        client.delete(
            f"/api/v1/workspaces/{seed['ws_a'].id}/members/{wsb_member['id']}",
            headers=h_admin,
        ).status_code
        == 200
    )

    reinvite = client.post(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
        json={"email": "wsb_admin@example.com", "role": "reviewer"},
        headers=h_admin,
    )
    assert reinvite.status_code == 201
    reinvite_token = email_spy.sent_messages[-1].action_url.split("token=")[-1]
    reactivated = client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token": reinvite_token},
        headers=h_wsb_admin,
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["role"] == "reviewer"

    # Expired and revoked invitation checks
    exp_inv = WorkspaceInvitation(
        workspace_id=seed["ws_a"].id,
        invited_email="wsb_admin@example.com",
        role=WorkspaceRole.ANALYST,
        token_hash=hash_token("expired-invite-token"),
        invited_by_user_id=seed["ws_a_admin"].id,
        expires_at=utc_now() - timedelta(hours=1),
    )
    db_session.add(exp_inv)
    db_session.commit()
    assert (
        client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": "expired-invite-token"},
            headers=h_wsb_admin,
        ).status_code
        == 400
    )

    # Revoked invitation cannot be accepted or resent
    rev_res = client.delete(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations/{exp_inv.id}",
        headers=h_admin,
    )
    assert rev_res.status_code == 200
    assert (
        client.post(
            f"/api/v1/workspaces/{seed['ws_a'].id}/invitations/{exp_inv.id}/resend",
            headers=h_admin,
        ).status_code
        == 409
    )


def test_platform_admin_users_workspaces_suspension_and_audit_isolation(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])

    # Workspace Admin blocked from all /admin/* routes
    assert client.get("/api/v1/admin/users", headers=h_admin).status_code == 403
    assert client.get("/api/v1/admin/workspaces", headers=h_admin).status_code == 403
    assert client.get("/api/v1/admin/audit-logs", headers=h_admin).status_code == 403
    assert (
        client.post(
            "/api/v1/admin/users",
            json={
                "username": "rogue",
                "email": "rogue@example.com",
                "full_name": "Rogue",
                "is_super_admin": True,
            },
            headers=h_admin,
        ).status_code
        == 403
    )

    # Super Admin can create a regular user (auto-generated password, must_change_password=True)
    create_u = client.post(
        "/api/v1/admin/users",
        json={
            "username": "new_analyst",
            "email": "new_analyst@example.com",
            "full_name": "New Analyst",
            "workspace_id": str(seed["ws_a"].id),
            "workspace_role": "analyst",
        },
        headers=h_sa,
    )
    assert create_u.status_code == 201
    temp_pw = create_u.json()["temporary_password"]
    assert temp_pw and len(temp_pw) >= 16
    assert create_u.json()["user"]["must_change_password"] is True
    new_user_id = create_u.json()["user"]["id"]

    # Super Admin can also create another Super Admin
    create_sa2 = client.post(
        "/api/v1/admin/users",
        json={
            "username": "superadmin2",
            "email": "super2@example.com",
            "full_name": "Super Admin Two",
            "initial_password": "AnotherSuperPass#2026!",
            "is_super_admin": True,
        },
        headers=h_sa,
    )
    assert create_sa2.status_code == 201
    assert create_sa2.json()["temporary_password"] is None
    assert create_sa2.json()["user"]["is_super_admin"] is True

    # New user logs in -> must_change_password=True -> blocked from /workspaces until password changed
    h_new = _login_headers(client, "new_analyst", temp_pw)
    assert client.get("/api/v1/workspaces", headers=h_new).status_code == 403

    # Deactivating new_analyst revokes their active sessions
    deact = client.patch(
        f"/api/v1/admin/users/{new_user_id}/status",
        json={"is_active": False},
        headers=h_sa,
    )
    assert deact.status_code == 200
    assert client.get("/api/v1/auth/me", headers=h_new).status_code == 401

    # Platform workspace listing exposes metadata only (no members/financials) and supports pagination
    ws_list = client.get("/api/v1/admin/workspaces?limit=1&offset=0", headers=h_sa)
    assert ws_list.status_code == 200
    assert ws_list.json()["total"] == 2
    assert len(ws_list.json()["items"]) == 1
    assert "members" not in ws_list.json()["items"][0]

    # Super Admin creates Workspace Gamma
    ws_gamma = client.post(
        "/api/v1/admin/workspaces",
        json={"name": "Workspace Gamma"},
        headers=h_sa,
    )
    assert ws_gamma.status_code == 201
    assert ws_gamma.json()["slug"] == "workspace-gamma"

    # Suspending Workspace Alpha blocks member access; reactivating restores it
    suspend = client.patch(
        f"/api/v1/admin/workspaces/{seed['ws_a'].id}/status",
        json={"is_active": False},
        headers=h_sa,
    )
    assert suspend.status_code == 200
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}", headers=h_admin).status_code == 403

    reactivate = client.patch(
        f"/api/v1/admin/workspaces/{seed['ws_a'].id}/status",
        json={"is_active": True},
        headers=h_sa,
    )
    assert reactivate.status_code == 200
    assert client.get(f"/api/v1/workspaces/{seed['ws_a'].id}", headers=h_admin).status_code == 200

    # Trigger a workspace-scoped audit event (workspace.updated)
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}",
            json={"name": "Workspace Alpha Final"},
            headers=h_admin,
        ).status_code
        == 200
    )

    # Platform audit logs return ONLY workspace_id IS NULL events (never workspace.updated)
    audit_res = client.get("/api/v1/admin/audit-logs?limit=50&offset=0", headers=h_sa)
    assert audit_res.status_code == 200
    event_types = {item["event_type"] for item in audit_res.json()["items"]}
    assert "admin.user_created" in event_types
    assert "admin.workspace_created" in event_types
    assert "workspace.updated" not in event_types

    # Verify workspace.updated actually exists in DB (just isolated from /admin/audit-logs)
    ws_event = db_session.scalar(
        select(SecurityAuditLog).where(SecurityAuditLog.event_type == "workspace.updated")
    )
    assert ws_event is not None and ws_event.workspace_id == seed["ws_a"].id


def test_concurrent_invitation_acceptance_on_postgresql(
    client: TestClient,
    db_session: Session,
    session_factory,
    email_spy: InMemoryEmailSender,
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])
    h_wsb_admin = _login_headers(client, "wsb_admin", seed["pw"])

    inv_res = client.post(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
        json={"email": "wsb_admin@example.com", "role": "analyst"},
        headers=h_admin,
    )
    assert inv_res.status_code == 201
    raw_token = email_spy.sent_messages[-1].action_url.split("token=")[-1]

    app = create_app()

    def _override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db

    def attempt_accept() -> int:
        with TestClient(app) as tc:
            res = tc.post(
                "/api/v1/workspaces/invitations/accept",
                json={"token": raw_token},
                headers=h_wsb_admin,
            )
            return res.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(attempt_accept)
        f2 = pool.submit(attempt_accept)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 400]

    db_session.expire_all()
    memberships = db_session.scalars(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == seed["ws_a"].id,
            WorkspaceMembership.user_id == seed["ws_b_admin"].id,
        )
    ).all()
    assert len(memberships) == 1
    assert memberships[0].is_active is True
    assert memberships[0].role == WorkspaceRole.ANALYST


def test_concurrent_duplicate_invitation_creation_on_postgresql(
    client: TestClient,
    db_session: Session,
    session_factory,
    email_spy: InMemoryEmailSender,
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])

    app = create_app()

    def _override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_email_sender] = lambda: email_spy

    def attempt_create() -> tuple[int, str | None]:
        with TestClient(app) as tc:
            res = tc.post(
                f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
                json={"email": "concurrent_invitee@example.com", "role": "analyst"},
                headers=h_admin,
            )
            code = res.json()["error"]["code"] if res.status_code >= 400 else None
            return res.status_code, code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(attempt_create)
        f2 = pool.submit(attempt_create)
        results = sorted([f1.result(), f2.result()], key=lambda item: item[0])

    assert results == [(201, None), (409, "INVITATION_ALREADY_PENDING")]

    db_session.expire_all()
    pending = db_session.scalars(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.workspace_id == seed["ws_a"].id,
            WorkspaceInvitation.invited_email == "concurrent_invitee@example.com",
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
    ).all()
    assert len(pending) == 1


def test_create_user_rejected_for_suspended_workspace(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])

    suspend = client.patch(
        f"/api/v1/admin/workspaces/{seed['ws_b'].id}/status",
        json={"is_active": False},
        headers=h_sa,
    )
    assert suspend.status_code == 200

    res = client.post(
        "/api/v1/admin/users",
        json={
            "username": "blocked_assign",
            "email": "blocked_assign@example.com",
            "full_name": "Blocked Assign",
            "workspace_id": str(seed["ws_b"].id),
            "workspace_role": "analyst",
        },
        headers=h_sa,
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "WORKSPACE_INACTIVE"

    created = db_session.scalar(
        select(User).where(User.username == "blocked_assign")
    )
    assert created is None


def test_email_validation_and_normalization(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])

    for invalid_email in ("not-an-email", "user@localhost", "bad email@example.com"):
        inv_err = client.post(
            f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
            json={"email": invalid_email, "role": "analyst"},
            headers=h_admin,
        )
        assert inv_err.status_code == 422

        user_err = client.post(
            "/api/v1/admin/users",
            json={
                "username": "badmail_user",
                "email": invalid_email,
                "full_name": "Bad Mail",
            },
            headers=h_sa,
        )
        assert user_err.status_code == 422

    # Positive normalization on both endpoints
    ok_inv = client.post(
        f"/api/v1/workspaces/{seed['ws_a'].id}/invitations",
        json={"email": "  Alice.Invite@Example.COM ", "role": "reviewer"},
        headers=h_admin,
    )
    assert ok_inv.status_code == 201
    assert ok_inv.json()["invited_email"] == "alice.invite@example.com"

    ok_user = client.post(
        "/api/v1/admin/users",
        json={
            "username": "alice_norm",
            "email": "  Alice.User@Example.COM ",
            "full_name": "Alice Norm",
        },
        headers=h_sa,
    )
    assert ok_user.status_code == 201
    assert ok_user.json()["user"]["email"] == "alice.user@example.com"


def test_member_listing_excludes_inactive_users(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])

    before = client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_admin)
    assert before.status_code == 200
    assert "wsa_analyst" in {m["username"] for m in before.json()}

    # Deactivate wsa_analyst at platform level -> excluded from workspace members
    deact = client.patch(
        f"/api/v1/admin/users/{seed['ws_a_analyst'].id}/status",
        json={"is_active": False},
        headers=h_sa,
    )
    assert deact.status_code == 200

    during = client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_admin)
    assert during.status_code == 200
    assert "wsa_analyst" not in {m["username"] for m in during.json()}

    # Reactivate -> restored to workspace members
    react = client.patch(
        f"/api/v1/admin/users/{seed['ws_a_analyst'].id}/status",
        json={"is_active": True},
        headers=h_sa,
    )
    assert react.status_code == 200

    after = client.get(f"/api/v1/workspaces/{seed['ws_a'].id}/members", headers=h_admin)
    assert after.status_code == 200
    assert "wsa_analyst" in {m["username"] for m in after.json()}


def test_admin_self_deactivation_user_filters_and_audit_log_filters(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])
    h_admin = _login_headers(client, "wsa_admin", seed["pw"])

    # Super Admin cannot deactivate self
    self_deact = client.patch(
        f"/api/v1/admin/users/{seed['sa'].id}/status",
        json={"is_active": False},
        headers=h_sa,
    )
    assert self_deact.status_code == 409
    assert self_deact.json()["error"]["code"] == "CANNOT_DEACTIVATE_SELF"

    # Deactivate one user and create one workspace + trigger a workspace event
    assert (
        client.patch(
            f"/api/v1/admin/users/{seed['ws_a_reviewer'].id}/status",
            json={"is_active": False},
            headers=h_sa,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}",
            json={"name": "Alpha Renamed"},
            headers=h_admin,
        ).status_code
        == 200
    )

    # Admin users search, is_active, limit, offset filters
    filtered_users = client.get(
        "/api/v1/admin/users?is_active=false&search=reviewer&limit=5&offset=0",
        headers=h_sa,
    )
    assert filtered_users.status_code == 200
    assert filtered_users.json()["total"] == 1
    assert filtered_users.json()["items"][0]["username"] == "wsa_reviewer"

    paginated_active = client.get(
        "/api/v1/admin/users?is_active=true&limit=2&offset=1",
        headers=h_sa,
    )
    assert paginated_active.status_code == 200
    assert paginated_active.json()["total"] == 4
    assert len(paginated_active.json()["items"]) == 2

    # Admin audit-logs event_type and actor_user_id filters (platform-only)
    deact_logs = client.get(
        f"/api/v1/admin/audit-logs?event_type=admin.user_deactivated&actor_user_id={seed['sa'].id}",
        headers=h_sa,
    )
    assert deact_logs.status_code == 200
    assert deact_logs.json()["total"] == 1
    assert deact_logs.json()["items"][0]["event_type"] == "admin.user_deactivated"

    # Attempting to query a workspace-scoped event type returns 0 items on /admin/audit-logs
    ws_event_logs = client.get(
        "/api/v1/admin/audit-logs?event_type=workspace.updated",
        headers=h_sa,
    )
    assert ws_event_logs.status_code == 200
    assert ws_event_logs.json()["total"] == 0
    assert ws_event_logs.json()["items"] == []


def test_workspace_audit_logs_rbac_and_tenant_isolation(
    client: TestClient, db_session: Session
) -> None:
    seed = _seed_multi_tenant(db_session)
    h_sa = _login_headers(client, "superadmin", seed["pw"])
    h_a_admin = _login_headers(client, "wsa_admin", seed["pw"])
    h_a_analyst = _login_headers(client, "wsa_analyst", seed["pw"])
    h_a_reviewer = _login_headers(client, "wsa_reviewer", seed["pw"])
    h_b_admin = _login_headers(client, "wsb_admin", seed["pw"])

    # Analyst and Reviewer are denied (while active)
    assert (
        client.get(
            f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs",
            headers=h_a_analyst,
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs",
            headers=h_a_reviewer,
        ).status_code
        == 403
    )

    # Generate platform event, ws_a event, and ws_b event
    assert (
        client.patch(
            f"/api/v1/admin/users/{seed['ws_a_reviewer'].id}/status",
            json={"is_active": False},
            headers=h_sa,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_a'].id}",
            json={"name": "Alpha Audit Scope"},
            headers=h_a_admin,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/workspaces/{seed['ws_b'].id}",
            json={"name": "Beta Audit Scope"},
            headers=h_b_admin,
        ).status_code
        == 200
    )

    # Workspace A Admin sees only Workspace A events (never platform or Workspace B)
    ws_a_logs = client.get(
        f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs?event_type=workspace.updated",
        headers=h_a_admin,
    )
    assert ws_a_logs.status_code == 200
    body = ws_a_logs.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    assert body["items"][0]["target_id"] == str(seed["ws_a"].id)
    assert body["items"][0]["actor_user_id"] == str(seed["ws_a_admin"].id)

    # Platform events are excluded from workspace audit logs
    platform_probe = client.get(
        f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs?event_type=admin.user_deactivated",
        headers=h_a_admin,
    )
    assert platform_probe.status_code == 200
    assert platform_probe.json()["total"] == 0

    # Super Admin without membership and cross-workspace Admin are denied
    sa_denied = client.get(
        f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs",
        headers=h_sa,
    )
    assert sa_denied.status_code == 403
    assert sa_denied.json()["error"]["code"] == "WORKSPACE_ACCESS_DENIED"

    cross_denied = client.get(
        f"/api/v1/workspaces/{seed['ws_a'].id}/audit-logs",
        headers=h_b_admin,
    )
    assert cross_denied.status_code == 403
    assert cross_denied.json()["error"]["code"] == "WORKSPACE_ACCESS_DENIED"
