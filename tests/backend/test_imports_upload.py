"""Tests for M03 WP-02 private storage, upload validation, and import batch APIs."""

from __future__ import annotations

import hashlib
import io
import os
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.storage import (  # noqa: E402
    GCSFileStorage,
    LocalFileStorage,
    StorageConfigurationError,
    StorageError,
    get_file_storage,
    validate_storage_key,
)
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    ImportBatch,
    ImportFile,
    SecurityAuditLog,
    StorageProvider,
    User,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)
from app.services.file_validation import sanitize_filename  # noqa: E402

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}


def _build_minimal_xlsx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"></workbook>',
        )
    return buf.getvalue()


def _require_isolated_test_db_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        pytest.skip("DATABASE_URL is not set; skipping PostgreSQL integration test.")
    try:
        parsed = make_url(raw)
    except ArgumentError:
        pytest.fail("Refusing to run tests with malformed DATABASE_URL.")
    if parsed.drivername not in _ALLOWED_SCHEMES:
        pytest.fail(f"Unsupported scheme '{parsed.drivername}'.")
    if (parsed.host or "").lower() not in _ALLOWED_HOSTS:
        pytest.fail(f"Non-local host '{parsed.host}'.")
    if (parsed.database or "") not in _ALLOWED_DATABASES:
        pytest.fail(f"Unapproved database '{parsed.database}'.")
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
                "TRUNCATE TABLE import_files, import_batches, security_audit_logs, "
                "auth_sessions, workspace_memberships, workspaces, users "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def storage_root(tmp_path: Path) -> Path:
    root = tmp_path / "private_uploads"
    root.mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture()
def client(
    session_factory,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    rate_limiter.reset()
    if not os.environ.get("JWT_SECRET_KEY"):
        monkeypatch.setenv(
            "JWT_SECRET_KEY",
            "wp02-test-secret-key-at-least-32-characters-long",
        )
    monkeypatch.setenv("STORAGE_PROVIDER", "local")
    monkeypatch.setenv("LOCAL_STORAGE_ROOT", str(storage_root))
    monkeypatch.setenv("MAX_UPLOAD_FILE_SIZE_BYTES", str(20 * 1024 * 1024))
    monkeypatch.setenv("MAX_UPLOAD_BATCH_SIZE_BYTES", str(50 * 1024 * 1024))
    monkeypatch.setenv("MAX_UPLOAD_FILES_PER_BATCH", "10")
    get_settings.cache_clear()

    app = create_app()

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


def _create_user_and_login(
    client: TestClient,
    db: Session,
    *,
    username: str,
    email: str,
    is_super_admin: bool = False,
    must_change_password: bool = False,
) -> tuple[User, str]:
    password = "StrongTestPassword!123"
    user = User(
        username=username,
        email=email,
        full_name=f"{username} Full",
        password_hash=hash_password(password),
        is_super_admin=is_super_admin,
        is_active=True,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": username, "password": password},
    )
    assert res.status_code == 200, res.text
    return user, res.json()["access_token"]


def _create_workspace_with_member(
    db: Session,
    *,
    name: str,
    slug: str,
    user: User,
    role: WorkspaceRole,
) -> Workspace:
    ws = Workspace(name=name, slug=slug, is_active=True, created_by_user_id=user.id)
    db.add(ws)
    db.flush()
    membership = WorkspaceMembership(
        workspace_id=ws.id,
        user_id=user.id,
        role=role,
        is_active=True,
    )
    db.add(membership)
    db.commit()
    db.refresh(ws)
    return ws


# ---------------------------------------------------------------------------
# Unit tests (no database required)
# ---------------------------------------------------------------------------


def test_local_storage_atomic_write_traversal_and_delete(tmp_path: Path):
    storage = LocalFileStorage(tmp_path / "uploads")
    key = "workspaces/1111/imports/2222/3333.csv"
    payload = b"invoice_no,amount\nINV-1,100.00\n"

    storage.put_file(
        key,
        io.BytesIO(payload),
        content_type="text/csv",
        expected_size=len(payload),
    )
    assert storage.exists(key) is True
    with storage.open_file(key) as handle:
        assert handle.read() == payload

    for bad_key in ("/etc/passwd", "../escape.csv", "a/../../b.csv", "a\\b.csv", "a\x00b.csv"):
        with pytest.raises(StorageError):
            validate_storage_key(bad_key)

    storage.delete_file(key)
    assert storage.exists(key) is False
    # Idempotent delete
    storage.delete_file(key)


def test_gcs_storage_configuration_and_adapter_no_silent_fallback():
    with pytest.raises(ValidationError):
        Settings(STORAGE_PROVIDER="gcs", GCS_BUCKET_NAME=None)

    settings = Settings(STORAGE_PROVIDER="gcs", GCS_BUCKET_NAME="rootcause-private-test")
    assert settings.STORAGE_PROVIDER == "gcs"

    with pytest.raises(StorageConfigurationError):
        GCSFileStorage("")

    mock_client = MagicMock()
    mock_bucket = MagicMock()
    mock_blob = MagicMock()
    mock_client.bucket.return_value = mock_bucket
    mock_bucket.blob.return_value = mock_blob
    mock_blob.exists.return_value = True

    gcs = GCSFileStorage("rootcause-private-test", key_prefix="staging", client=mock_client)
    assert gcs.provider == StorageProvider.GCS
    gcs.put_file(
        "workspaces/w/imports/b/f.csv",
        io.BytesIO(b"a,b\n1,2\n"),
        content_type="text/csv",
        expected_size=8,
    )
    mock_bucket.blob.assert_called_with("staging/workspaces/w/imports/b/f.csv")
    mock_blob.upload_from_file.assert_called_once()
    assert gcs.exists("workspaces/w/imports/b/f.csv") is True
    gcs.delete_file("workspaces/w/imports/b/f.csv")
    mock_blob.delete.assert_called_once()

    # Never falls back to local when GCS client init fails without bucket
    with pytest.raises(StorageConfigurationError):
        get_file_storage(Settings.model_construct(STORAGE_PROVIDER="gcs", GCS_BUCKET_NAME=""))


def test_sanitize_filename_prevents_traversal_and_control_chars():
    assert sanitize_filename("../../etc/passwd.csv", expected_ext="csv") == "passwd.csv"
    assert sanitize_filename("C:\\Users\\test\\..\\inv\x00.xlsx", expected_ext="xlsx") == "inv.xlsx"
    assert sanitize_filename("...", expected_ext="csv") == "upload.csv"


# ---------------------------------------------------------------------------
# Integration tests (isolated PostgreSQL)
# ---------------------------------------------------------------------------


def test_upload_permissions_and_workspace_isolation(
    client: TestClient,
    db_session: Session,
):
    admin_user, admin_token = _create_user_and_login(
        client, db_session, username="ws_admin", email="admin@example.com"
    )
    analyst_user, analyst_token = _create_user_and_login(
        client, db_session, username="ws_analyst", email="analyst@example.com"
    )
    reviewer_user, reviewer_token = _create_user_and_login(
        client, db_session, username="ws_reviewer", email="reviewer@example.com"
    )
    super_user, super_token = _create_user_and_login(
        client,
        db_session,
        username="super_admin",
        email="super@example.com",
        is_super_admin=True,
    )

    ws_a = _create_workspace_with_member(
        db_session, name="Workspace A", slug="ws-a", user=admin_user, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    db_session.add_all(
        [
            WorkspaceMembership(workspace_id=ws_a.id, user_id=analyst_user.id, role=WorkspaceRole.ANALYST, is_active=True),
            WorkspaceMembership(workspace_id=ws_a.id, user_id=reviewer_user.id, role=WorkspaceRole.REVIEWER, is_active=True),
        ]
    )
    ws_b = _create_workspace_with_member(
        db_session, name="Workspace B", slug="ws-b", user=super_user, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    db_session.commit()

    csv_bytes = b"invoice_number,amount\nINV-100,250.00\n"

    # Unauthenticated -> 401
    unauth = client.post(
        "/api/v1/imports/batches",
        data={"document_type": "invoice"},
        files=[("files", ("inv.csv", csv_bytes, "text/csv"))],
    )
    assert unauth.status_code == 401

    # Super Admin without WS-A membership -> 403
    super_denied = client.post(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {super_token}", "X-Workspace-ID": str(ws_a.id)},
        data={"document_type": "invoice"},
        files=[("files", ("inv.csv", csv_bytes, "text/csv"))],
    )
    assert super_denied.status_code == 403

    # Reviewer cannot upload -> 403
    reviewer_denied = client.post(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {reviewer_token}", "X-Workspace-ID": str(ws_a.id)},
        data={"document_type": "invoice"},
        files=[("files", ("inv.csv", csv_bytes, "text/csv"))],
    )
    assert reviewer_denied.status_code == 403
    assert reviewer_denied.json()["error"]["code"] == "INSUFFICIENT_WORKSPACE_ROLE"

    # Analyst can upload -> 201
    analyst_ok = client.post(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {analyst_token}", "X-Workspace-ID": str(ws_a.id)},
        data={"document_type": "invoice"},
        files=[("files", ("../../evil/jan_invoices.csv", csv_bytes, "application/vnd.ms-excel"))],
    )
    assert analyst_ok.status_code == 201, analyst_ok.text
    batch = analyst_ok.json()["batch"]
    assert batch["status"] == "pending"
    assert batch["document_type"] == "invoice"
    assert batch["file_count"] == 1
    assert batch["files"][0]["original_filename"] == "jan_invoices.csv"
    assert batch["files"][0]["content_type"] == "text/csv"
    assert "storage_key" not in batch["files"][0]
    assert "storage_provider" not in batch["files"][0]

    # Reviewer CAN list and inspect detail in WS-A
    rev_list = client.get(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {reviewer_token}", "X-Workspace-ID": str(ws_a.id)},
    )
    assert rev_list.status_code == 200
    assert rev_list.json()["total"] == 1

    rev_detail = client.get(
        f"/api/v1/imports/batches/{batch['id']}",
        headers={"Authorization": f"Bearer {reviewer_token}", "X-Workspace-ID": str(ws_a.id)},
    )
    assert rev_detail.status_code == 200

    # Cross-workspace detail lookup from WS-B -> 404
    cross_detail = client.get(
        f"/api/v1/imports/batches/{batch['id']}",
        headers={"Authorization": f"Bearer {super_token}", "X-Workspace-ID": str(ws_b.id)},
    )
    assert cross_detail.status_code == 404

    # Workspace Admin can upload .xlsx
    xlsx_bytes = _build_minimal_xlsx_bytes()
    admin_ok = client.post(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {admin_token}", "X-Workspace-ID": str(ws_a.id)},
        data={"document_type": "purchase_order"},
        files=[
            (
                "files",
                (
                    "po_export.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            )
        ],
    )
    assert admin_ok.status_code == 201

    # Audit log recorded
    audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.workspace_id == ws_a.id,
            SecurityAuditLog.event_type == "import.batch_created",
            SecurityAuditLog.target_id == batch["id"],
        )
    )
    assert audit is not None


def test_upload_validation_limits_and_duplicate_warnings(
    client: TestClient,
    db_session: Session,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="dup_user", email="dup@example.com"
    )
    ws_1 = _create_workspace_with_member(
        db_session, name="WS One", slug="ws-1", user=user, role=WorkspaceRole.ANALYST
    )
    ws_2 = _create_workspace_with_member(
        db_session, name="WS Two", slug="ws-2", user=user, role=WorkspaceRole.ANALYST
    )
    headers_ws1 = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws_1.id)}
    headers_ws2 = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws_2.id)}

    # Reject empty, legacy .xls, spoofed PNG-as-CSV, and malformed .xlsx
    bad_cases = [
        ("empty.csv", b"", "text/csv", 400, "EMPTY_FILE"),
        ("legacy.xls", b"dummy", "application/vnd.ms-excel", 400, "UNSUPPORTED_FILE_TYPE"),
        ("fake.csv", b"\x89PNG\r\n\x1a\n\x00\x00", "text/csv", 400, "MALFORMED_FILE"),
        (
            "fake.xlsx",
            b"not-a-zip-file",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            400,
            "MALFORMED_FILE",
        ),
    ]
    for fname, content, mime, expected_status, expected_code in bad_cases:
        res = client.post(
            "/api/v1/imports/batches",
            headers=headers_ws1,
            data={"document_type": "invoice"},
            files=[("files", (fname, content, mime))],
        )
        assert res.status_code == expected_status, (fname, res.text)
        assert res.json()["error"]["code"] == expected_code

    # Enforce per-file size limit (temporarily set small limit)
    monkeypatch.setenv("MAX_UPLOAD_FILE_SIZE_BYTES", "1024")
    monkeypatch.setenv("MAX_UPLOAD_BATCH_SIZE_BYTES", "2048")
    get_settings.cache_clear()
    too_big = client.post(
        "/api/v1/imports/batches",
        headers=headers_ws1,
        data={"document_type": "invoice"},
        files=[("files", ("big.csv", b"a,b\n" + b"1,2\n" * 400, "text/csv"))],
    )
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "FILE_TOO_LARGE"

    # Restore limits for duplicate tests
    monkeypatch.setenv("MAX_UPLOAD_FILE_SIZE_BYTES", str(20 * 1024 * 1024))
    monkeypatch.setenv("MAX_UPLOAD_BATCH_SIZE_BYTES", str(50 * 1024 * 1024))
    get_settings.cache_clear()

    payload = b"payment_ref,amount\nPAY-01,500.00\n"
    expected_hash = hashlib.sha256(payload).hexdigest()

    first = client.post(
        "/api/v1/imports/batches",
        headers=headers_ws1,
        data={"document_type": "payment"},
        files=[("files", ("payments_jan.csv", payload, "text/csv"))],
    )
    assert first.status_code == 201
    first_batch = first.json()["batch"]
    assert first_batch["files"][0]["file_hash"] == expected_hash
    assert first_batch["files"][0]["duplicate_warning"] is None

    # Duplicate upload in same workspace -> allowed with warning
    second = client.post(
        "/api/v1/imports/batches",
        headers=headers_ws1,
        data={"document_type": "payment"},
        files=[("files", ("payments_jan_copy.csv", payload, "text/csv"))],
    )
    assert second.status_code == 201
    second_batch = second.json()["batch"]
    warning = second_batch["files"][0]["duplicate_warning"]
    assert warning is not None
    assert warning["is_duplicate"] is True
    assert warning["previous_import_batch_id"] == first_batch["id"]
    assert warning["previous_filename"] == "payments_jan.csv"

    # Identical file in WS-2 -> NOT flagged as duplicate across workspaces
    other_ws = client.post(
        "/api/v1/imports/batches",
        headers=headers_ws2,
        data={"document_type": "payment"},
        files=[("files", ("payments_jan.csv", payload, "text/csv"))],
    )
    assert other_ws.status_code == 201
    assert other_ws.json()["batch"]["files"][0]["duplicate_warning"] is None

    # Filtering & search in WS-1
    filtered = client.get(
        "/api/v1/imports/batches?document_type=payment&search=copy",
        headers=headers_ws1,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == second_batch["id"]
    assert filtered.json()["items"][0]["has_duplicate_files"] is True

    # Verify physical file exists in private local storage root
    stored_files = list(storage_root.rglob("*.csv"))
    assert len(stored_files) == 3


def test_db_failure_cleans_up_written_storage_files(
    client: TestClient,
    db_session: Session,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="fail_user", email="fail@example.com"
    )
    ws = _create_workspace_with_member(
        db_session, name="WS Fail", slug="ws-fail", user=user, role=WorkspaceRole.ANALYST
    )

    def boom(*_args, **_kwargs):
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(Session, "commit", boom)

    with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
        client.post(
            "/api/v1/imports/batches",
            headers={"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)},
            data={"document_type": "goods_receipt"},
            files=[("files", ("gr_01.csv", b"gr_no,qty\nGR-1,10\n", "text/csv"))],
        )

    # Zero orphaned files in storage and zero partial batches in DB
    assert list(storage_root.rglob("*.csv")) == []
    assert db_session.scalar(select(ImportBatch).where(ImportBatch.workspace_id == ws.id)) is None
    assert db_session.scalar(select(ImportFile).where(ImportFile.workspace_id == ws.id)) is None


def test_multifile_storage_failure_cleans_up_prior_written_files(
    client: TestClient,
    db_session: Session,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="storage_fail", email="storage_fail@example.com"
    )
    ws = _create_workspace_with_member(
        db_session, name="WS Storage Fail", slug="ws-storage-fail", user=user, role=WorkspaceRole.ANALYST
    )

    original_put = LocalFileStorage.put_file
    calls = 0

    def fail_on_second(self, storage_key, stream, *, content_type, expected_size):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StorageError("Simulated storage write failure on second file")
        return original_put(
            self,
            storage_key,
            stream,
            content_type=content_type,
            expected_size=expected_size,
        )

    monkeypatch.setattr(LocalFileStorage, "put_file", fail_on_second)

    with pytest.raises(StorageError, match="Simulated storage write failure"):
        client.post(
            "/api/v1/imports/batches",
            headers={"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)},
            data={"document_type": "invoice"},
            files=[
                ("files", ("first.csv", b"inv,amt\nI1,10\n", "text/csv")),
                ("files", ("second.csv", b"inv,amt\nI2,20\n", "text/csv")),
            ],
        )

    assert calls == 2
    assert list(storage_root.rglob("*.csv")) == []
    assert db_session.scalar(select(ImportBatch).where(ImportBatch.workspace_id == ws.id)) is None
    assert db_session.scalar(select(ImportFile).where(ImportFile.workspace_id == ws.id)) is None


def test_upload_rejects_too_many_files_and_batch_size_exceeded(
    client: TestClient,
    db_session: Session,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="limit_user", email="limit_user@example.com"
    )
    ws = _create_workspace_with_member(
        db_session, name="WS Limits", slug="ws-limits", user=user, role=WorkspaceRole.ANALYST
    )
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)}

    # > 10 files -> 400 TOO_MANY_FILES
    eleven_files = [
        ("files", (f"f{i}.csv", b"a,b\n1,2\n", "text/csv")) for i in range(11)
    ]
    too_many = client.post(
        "/api/v1/imports/batches",
        headers=headers,
        data={"document_type": "invoice"},
        files=eleven_files,
    )
    assert too_many.status_code == 400
    assert too_many.json()["error"]["code"] == "TOO_MANY_FILES"

    # Multi-file combined batch size > MAX_UPLOAD_BATCH_SIZE_BYTES -> 413 BATCH_SIZE_EXCEEDED
    monkeypatch.setenv("MAX_UPLOAD_FILE_SIZE_BYTES", "2048")
    monkeypatch.setenv("MAX_UPLOAD_BATCH_SIZE_BYTES", "3072")
    get_settings.cache_clear()

    chunk_csv = b"a,b\n" + b"1,2\n" * 440  # ~1764 bytes (< 2048), 2 files > 3072
    batch_too_big = client.post(
        "/api/v1/imports/batches",
        headers=headers,
        data={"document_type": "invoice"},
        files=[
            ("files", ("part1.csv", chunk_csv, "text/csv")),
            ("files", ("part2.csv", chunk_csv, "text/csv")),
        ],
    )
    assert batch_too_big.status_code == 413
    assert batch_too_big.json()["error"]["code"] == "BATCH_SIZE_EXCEEDED"
    assert list(storage_root.rglob("*.csv")) == []
    assert db_session.scalar(select(ImportBatch).where(ImportBatch.workspace_id == ws.id)) is None


def test_upload_blocked_when_password_change_required(
    client: TestClient,
    db_session: Session,
    storage_root: Path,
):
    user, token = _create_user_and_login(
        client,
        db_session,
        username="temp_pw_user",
        email="temp_pw@example.com",
        must_change_password=True,
    )
    ws = _create_workspace_with_member(
        db_session, name="WS TempPW", slug="ws-temppw", user=user, role=WorkspaceRole.ANALYST
    )

    res = client.post(
        "/api/v1/imports/batches",
        headers={"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)},
        data={"document_type": "invoice"},
        files=[("files", ("inv.csv", b"a,b\n1,2\n", "text/csv"))],
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
    assert list(storage_root.rglob("*.csv")) == []
    assert db_session.scalar(select(ImportBatch).where(ImportBatch.workspace_id == ws.id)) is None
    assert db_session.scalar(select(ImportFile).where(ImportFile.workspace_id == ws.id)) is None
