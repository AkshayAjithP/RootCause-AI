"""PostgreSQL tests for WP-06.1 models, constraints, and Alembic migrations."""

import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import (  # noqa: E402
    AuthSession,
    Base,
    PasswordResetToken,
    SecurityAuditLog,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    WorkspaceRole,
    utc_now,
)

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


EXPECTED_TABLES = {
    "users",
    "workspaces",
    "workspace_memberships",
    "workspace_invitations",
    "auth_sessions",
    "password_reset_tokens",
    "security_audit_logs",
}


@pytest.fixture(scope="module")
def pg_engine():
    db_url = _require_isolated_test_db_url()
    engine = create_engine(db_url)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        conn.commit()
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(pg_engine):
    SessionLocal = sessionmaker(bind=pg_engine, autocommit=False, autoflush=False)
    session: Session = SessionLocal()
    try:
        # Clean all 7 tables between tests in reverse dependency order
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


def test_model_metadata_and_table_registration() -> None:
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables.keys()))


def test_isolated_test_db_url_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    for accepted in (
        "postgresql+psycopg://akshay@localhost:5432/rootcause_wp06_test?sslmode=disable",
        "postgresql://postgres:postgres@127.0.0.1:5432/rootcause_test",
        "postgresql+psycopg://postgres:postgres@[::1]:5432/rootcause_test",
    ):
        monkeypatch.setenv("DATABASE_URL", accepted)
        assert _require_isolated_test_db_url() == accepted

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(pytest.skip.Exception):
        _require_isolated_test_db_url()

    for rejected in (
        "not-a-valid-url",
        "sqlite:///./test.db",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/rootcause_test",
        "postgresql+psycopg://user:pass@ep-123.us-east-2.aws.neon.tech/neondb?sslmode=require",
        "postgresql+psycopg://user:pass@db.example.com:5432/rootcause_wp06_test",
        "postgresql+psycopg://postgres:postgres@localhost:5432/neondb",
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
    ):
        monkeypatch.setenv("DATABASE_URL", rejected)
        with pytest.raises(pytest.fail.Exception):
            _require_isolated_test_db_url()


def test_alembic_upgrade_downgrade_reupgrade_on_postgresql(pg_engine) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with pg_engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
        conn.commit()
        tables_after_down = set(inspect(conn).get_table_names(schema="public"))
        assert EXPECTED_TABLES.isdisjoint(tables_after_down)

        command.upgrade(cfg, "head")
        conn.commit()
        tables_after_up = set(inspect(conn).get_table_names(schema="public"))
        assert EXPECTED_TABLES.issubset(tables_after_up)


def test_unique_username_and_email_constraints(db_session: Session) -> None:
    u1 = User(
        username="alice",
        email="alice@example.com",
        full_name="Alice One",
        password_hash="argon2id$hash1",
    )
    db_session.add(u1)
    db_session.commit()

    # Duplicate username
    u_dup_user = User(
        username="alice",
        email="alice2@example.com",
        full_name="Alice Two",
        password_hash="argon2id$hash2",
    )
    db_session.add(u_dup_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Duplicate email
    u_dup_email = User(
        username="alice2",
        email="alice@example.com",
        full_name="Alice Three",
        password_hash="argon2id$hash3",
    )
    db_session.add(u_dup_email)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_unique_workspace_slug_and_membership_constraints(db_session: Session) -> None:
    admin = User(
        username="admin1",
        email="admin1@example.com",
        full_name="Admin One",
        password_hash="argon2id$hash",
        is_super_admin=True,
    )
    db_session.add(admin)
    db_session.commit()

    ws1 = Workspace(
        name="Acme Finance",
        slug="acme-finance",
        created_by_user_id=admin.id,
    )
    db_session.add(ws1)
    db_session.commit()

    # Duplicate slug
    ws_dup = Workspace(
        name="Acme Duplicate",
        slug="acme-finance",
        created_by_user_id=admin.id,
    )
    db_session.add(ws_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Valid membership
    m1 = WorkspaceMembership(
        workspace_id=ws1.id,
        user_id=admin.id,
        role=WorkspaceRole.WORKSPACE_ADMIN,
    )
    db_session.add(m1)
    db_session.commit()

    # Duplicate (workspace_id, user_id)
    m_dup = WorkspaceMembership(
        workspace_id=ws1.id,
        user_id=admin.id,
        role=WorkspaceRole.ANALYST,
    )
    db_session.add(m_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_key_integrity_and_role_check_constraints(db_session: Session) -> None:
    # Foreign key failure on non-existent user
    bad_session = AuthSession(
        user_id=uuid.uuid4(),
        refresh_token_hash="a" * 64,
        family_id=uuid.uuid4(),
        expires_at=utc_now() + timedelta(days=7),
    )
    db_session.add(bad_session)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Create valid user & workspace
    user = User(
        username="roleuser",
        email="roleuser@example.com",
        full_name="Role User",
        password_hash="argon2id$hash",
    )
    db_session.add(user)
    db_session.flush()

    ws = Workspace(
        name="Role WS",
        slug="role-ws",
        created_by_user_id=user.id,
    )
    db_session.add(ws)
    db_session.commit()

    # Valid workspace roles succeed
    for idx, role in enumerate(
        (WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST, WorkspaceRole.REVIEWER)
    ):
        inv = WorkspaceInvitation(
            workspace_id=ws.id,
            invited_email=f"invitee{idx}@example.com",
            role=role,
            token_hash=f"{idx}" * 64,
            invited_by_user_id=user.id,
            expires_at=utc_now() + timedelta(days=7),
        )
        db_session.add(inv)
    db_session.commit()

    # Invalid role rejected by PostgreSQL CHECK constraint
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO workspace_memberships "
                "(id, workspace_id, user_id, role, is_active) "
                "VALUES (:id, :ws_id, :u_id, 'super_admin', true)"
            ),
            {"id": uuid.uuid4(), "ws_id": ws.id, "u_id": user.id},
        )
        db_session.commit()
    db_session.rollback()


def test_token_hash_uniqueness_and_nullable_fields(db_session: Session) -> None:
    user = User(
        username="tokenuser",
        email="tokenuser@example.com",
        full_name="Token User",
        password_hash="argon2id$hash",
    )
    db_session.add(user)
    db_session.commit()

    assert user.must_change_password is True
    assert user.is_super_admin is False
    assert user.password_changed_at is None
    assert user.last_login_at is None

    reset1 = PasswordResetToken(
        user_id=user.id,
        token_hash="b" * 64,
        expires_at=utc_now() + timedelta(minutes=30),
    )
    db_session.add(reset1)
    db_session.commit()
    assert reset1.used_at is None

    reset_dup = PasswordResetToken(
        user_id=user.id,
        token_hash="b" * 64,
        expires_at=utc_now() + timedelta(minutes=30),
    )
    db_session.add(reset_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_audit_logs_are_preserved_when_user_or_workspace_deleted(
    db_session: Session,
) -> None:
    actor = User(
        username="auditactor",
        email="auditactor@example.com",
        full_name="Audit Actor",
        password_hash="argon2id$hash",
    )
    creator = User(
        username="creator",
        email="creator@example.com",
        full_name="Creator",
        password_hash="argon2id$hash",
    )
    db_session.add_all([actor, creator])
    db_session.flush()

    ws = Workspace(
        name="Audit WS",
        slug="audit-ws",
        created_by_user_id=creator.id,
    )
    db_session.add(ws)
    db_session.flush()

    log = SecurityAuditLog(
        actor_user_id=actor.id,
        workspace_id=ws.id,
        event_type="auth.login_succeeded",
        target_type="user",
        target_id=str(actor.id),
        metadata_json={"method": "password"},
        correlation_id="corr-audit-1",
    )
    db_session.add(log)
    db_session.commit()
    log_id = log.id

    # Deleting actor and workspace must preserve the audit log with NULL FKs
    db_session.delete(ws)
    db_session.delete(actor)
    db_session.commit()

    preserved = db_session.get(SecurityAuditLog, log_id)
    assert preserved is not None
    assert preserved.actor_user_id is None
    assert preserved.workspace_id is None
    assert preserved.event_type == "auth.login_succeeded"
