"""PostgreSQL integration tests for M03 WP-05 batch validation, duplicates, and retries."""

from __future__ import annotations

import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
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

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    FinancialDocumentType,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    PurchaseOrder,
    SecurityAuditLog,
    StorageProvider,
    User,
    Vendor,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)
from app.repositories.validation_repo import ValidationRepository  # noqa: E402
from app.services.normalization.engine import compute_row_hash  # noqa: E402
from app.services.validation_service import ValidationService  # noqa: E402

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}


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
                "TRUNCATE TABLE purchase_order_lines, purchase_orders, vendors, "
                "validation_issues, import_records, import_files, import_batches, "
                "column_mappings, security_audit_logs, auth_sessions, "
                "workspace_memberships, workspaces, users RESTART IDENTITY CASCADE"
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
            "wp05-test-secret-key-at-least-32-characters-long",
        )
    monkeypatch.setenv("STORAGE_PROVIDER", "local")
    monkeypatch.setenv("LOCAL_STORAGE_ROOT", str(storage_root))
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
) -> tuple[User, str]:
    password = "StrongTestPassword!123"
    user = User(
        username=username,
        email=email,
        full_name=f"{username} Full",
        password_hash=hash_password(password),
        is_super_admin=is_super_admin,
        is_active=True,
        must_change_password=False,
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
    db.add(
        WorkspaceMembership(
            workspace_id=ws.id,
            user_id=user.id,
            role=role,
            is_active=True,
        )
    )
    db.commit()
    db.refresh(ws)
    return ws


def test_batch_validation_lifecycle_retry_rbac_and_issues(
    client: TestClient,
    db_session: Session,
):
    analyst, analyst_token = _create_user_and_login(
        client, db_session, username="val_analyst", email="val_analyst@example.com"
    )
    reviewer, reviewer_token = _create_user_and_login(
        client, db_session, username="val_reviewer", email="val_reviewer@example.com"
    )
    super_u, super_token = _create_user_and_login(
        client, db_session, username="val_super", email="val_super@example.com", is_super_admin=True
    )

    ws_a = _create_workspace_with_member(
        db_session, name="WS A", slug="ws-a", user=analyst, role=WorkspaceRole.ANALYST
    )
    db_session.add(
        WorkspaceMembership(workspace_id=ws_a.id, user_id=reviewer.id, role=WorkspaceRole.REVIEWER, is_active=True)
    )
    ws_b = _create_workspace_with_member(
        db_session, name="WS B", slug="ws-b", user=super_u, role=WorkspaceRole.WORKSPACE_ADMIN
    )
    db_session.commit()

    headers_a = {"Authorization": f"Bearer {analyst_token}", "X-Workspace-ID": str(ws_a.id)}
    headers_rev = {"Authorization": f"Bearer {reviewer_token}", "X-Workspace-ID": str(ws_a.id)}
    headers_b = {"Authorization": f"Bearer {super_token}", "X-Workspace-ID": str(ws_b.id)}

    csv_payload = (
        b"invoice_no,vendor_name,currency,subtotal,tax,total,inv_date,due_date\n"
        b"INV-1,Acme,USD,100.00,10.00,110.00,2026-12-10,2026-12-01\n"  # valid + due_date warning
        b"INV-1,Acme,USD,100.00,10.00,110.00,2026-12-10,2026-12-01\n"  # duplicate in batch
        b"INV-2,Beta,USD,50.00,5.00,99.00,03/04/2026,2026-12-20\n"     # ambiguous date + total mismatch
    )
    up = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "invoice"},
        files=[("files", ("invoices.csv", csv_payload, "text/csv"))],
    )
    assert up.status_code == 201
    batch_id = up.json()["batch"]["id"]
    file_id = up.json()["batch"]["files"][0]["id"]

    # Unmapped batch rejected -> 400 FILE_NOT_MAPPED
    unmapped = client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers_a)
    assert unmapped.status_code == 400
    assert unmapped.json()["error"]["code"] == "FILE_NOT_MAPPED"

    # Save mapping
    save_map = client.put(
        f"/api/v1/imports/files/{file_id}/mapping",
        headers=headers_a,
        json={
            "header_row_number": 1,
            "field_mappings": {
                "invoice_number": "invoice_no",
                "vendor_name_raw": "vendor_name",
                "currency": "currency",
                "subtotal_amount": "subtotal",
                "tax_amount": "tax",
                "total_amount": "total",
                "invoice_date": "inv_date",
                "due_date": "due_date",
            },
        },
    )
    assert save_map.status_code == 200

    # Reviewer cannot validate -> 403; cross-workspace -> 404
    assert client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers_rev).status_code == 403
    assert client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers_b).status_code == 404

    # Analyst validates batch -> 200 VALIDATED
    val_res = client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers_a)
    assert val_res.status_code == 200, val_res.text
    batch = val_res.json()
    assert batch["status"] == "validated"
    assert batch["total_rows"] == 3
    assert batch["valid_rows"] == 1
    assert batch["skipped_rows"] == 1
    assert batch["invalid_rows"] == 1

    # Reviewer can inspect records & issues
    recs = client.get(f"/api/v1/imports/batches/{batch_id}/records", headers=headers_rev)
    assert recs.status_code == 200
    assert recs.json()["total"] == 3

    err_issues = client.get(
        f"/api/v1/imports/batches/{batch_id}/issues?severity=error",
        headers=headers_rev,
    )
    assert err_issues.status_code == 200
    err_codes = {i["issue_code"] for i in err_issues.json()["items"]}
    assert "NORMALIZATION_AMBIGUOUS_DATE" in err_codes
    assert "INVOICE_TOTAL_MISMATCH" in err_codes

    # Re-validate with explicit date_format="%d/%m/%Y" clears prior unpersisted issues/records cleanly
    reval_res = client.post(
        f"/api/v1/imports/batches/{batch_id}/validate",
        headers=headers_a,
        json={"date_format": "%d/%m/%Y"},
    )
    assert reval_res.status_code == 200, reval_res.text
    err_after = client.get(
        f"/api/v1/imports/batches/{batch_id}/issues?severity=error",
        headers=headers_a,
    ).json()
    codes_after = {i["issue_code"] for i in err_after["items"]}
    assert "NORMALIZATION_AMBIGUOUS_DATE" not in codes_after
    assert "INVOICE_TOTAL_MISMATCH" in codes_after

    # Audit log recorded
    assert (
        db_session.scalar(
            select(SecurityAuditLog).where(
                SecurityAuditLog.workspace_id == ws_a.id,
                SecurityAuditLog.event_type == "import.batch_validated",
            )
        )
        is not None
    )


def test_duplicate_vs_conflict_detection_and_persisted_guardrail(
    client: TestClient,
    db_session: Session,
):
    user, token = _create_user_and_login(
        client, db_session, username="dup_conf_u", email="dup_conf@example.com"
    )
    ws_a = _create_workspace_with_member(
        db_session, name="WS A", slug="ws-a", user=user, role=WorkspaceRole.ANALYST
    )
    ws_b = _create_workspace_with_member(
        db_session, name="WS B", slug="ws-b", user=user, role=WorkspaceRole.ANALYST
    )

    # Seed existing committed PO-100 in WS A
    vendor = Vendor(workspace_id=ws_a.id, canonical_name="Acme", normalized_name="acme")
    db_session.add(vendor)
    db_session.flush()

    seed_batch = ImportBatch(
        workspace_id=ws_a.id,
        uploaded_by_user_id=user.id,
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        status=ImportBatchStatus.COMPLETED,
    )
    db_session.add(seed_batch)
    db_session.flush()

    seed_file = ImportFile(
        workspace_id=ws_a.id,
        import_batch_id=seed_batch.id,
        original_filename="seed.csv",
        content_type="text/csv",
        file_size_bytes=50,
        file_hash="a" * 64,
        storage_provider=StorageProvider.LOCAL,
        storage_key="workspaces/seed/imports/seed/seed.csv",
    )
    db_session.add(seed_file)
    db_session.flush()

    exact_raw = {
        "po_number": "PO-100",
        "vendor_name_raw": "Acme",
        "currency": "USD",
        "total_amount": "500.00",
        "order_date": "2026-12-01",
    }
    seed_rec = ImportRecord(
        workspace_id=ws_a.id,
        import_batch_id=seed_batch.id,
        import_file_id=seed_file.id,
        row_number=2,
        row_hash=compute_row_hash(exact_raw),
        raw_payload=exact_raw,
        normalized_payload=exact_raw,
        status=ImportRecordStatus.PERSISTED,
    )
    db_session.add(seed_rec)
    db_session.flush()

    db_session.add(
        PurchaseOrder(
            workspace_id=ws_a.id,
            vendor_id=vendor.id,
            import_batch_id=seed_batch.id,
            import_record_id=seed_rec.id,
            po_number="PO-100",
            vendor_name_raw="Acme",
            currency="USD",
            total_amount=Decimal("500.0000"),
            order_date=date(2026, 12, 1),
        )
    )
    db_session.commit()

    headers_a = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws_a.id)}
    headers_b = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws_b.id)}

    # Cannot re-validate a batch that already has PERSISTED records -> 409
    assert (
        client.post(f"/api/v1/imports/batches/{seed_batch.id}/validate", headers=headers_a).status_code
        == 409
    )

    # Batch A1: (1) exact PO-100 duplicate -> skipped_rows=1, (2) fresh PO-200 -> valid_rows=1
    csv_dup = (
        b"po_number,vendor_name_raw,currency,total_amount,order_date\n"
        b"PO-100,Acme,USD,500.00,2026-12-01\n"
        b"PO-200,Acme,USD,200.00,2026-12-02\n"
    )
    up_a1 = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "purchase_order"},
        files=[("files", ("pos_dup.csv", csv_dup, "text/csv"))],
    )
    batch_a1 = up_a1.json()["batch"]["id"]
    file_a1 = up_a1.json()["batch"]["files"][0]["id"]
    po_mapping = {
        "header_row_number": 1,
        "field_mappings": {
            "po_number": "po_number",
            "vendor_name_raw": "vendor_name_raw",
            "currency": "currency",
            "total_amount": "total_amount",
            "order_date": "order_date",
        },
    }
    client.put(f"/api/v1/imports/files/{file_a1}/mapping", headers=headers_a, json=po_mapping)
    val_a1 = client.post(f"/api/v1/imports/batches/{batch_a1}/validate", headers=headers_a).json()
    assert val_a1["total_rows"] == 2
    assert val_a1["skipped_rows"] == 1
    assert val_a1["valid_rows"] == 1

    # Batch A2: changed PO-100 (650.00 vs committed 500.00) -> conflict_rows=1
    csv_conflict = (
        b"po_number,vendor_name_raw,currency,total_amount,order_date\n"
        b"PO-100,Acme,USD,650.00,2026-12-01\n"
    )
    up_a2 = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "purchase_order"},
        files=[("files", ("pos_conflict.csv", csv_conflict, "text/csv"))],
    )
    batch_a2 = up_a2.json()["batch"]["id"]
    file_a2 = up_a2.json()["batch"]["files"][0]["id"]
    client.put(f"/api/v1/imports/files/{file_a2}/mapping", headers=headers_a, json=po_mapping)
    val_a2 = client.post(f"/api/v1/imports/batches/{batch_a2}/validate", headers=headers_a).json()
    assert val_a2["total_rows"] == 1
    assert val_a2["conflict_rows"] == 1

    # Same file in WS B -> VALID (no cross-workspace duplicate/conflict leakage)
    up_b = client.post(
        "/api/v1/imports/batches",
        headers=headers_b,
        data={"document_type": "purchase_order"},
        files=[("files", ("pos.csv", csv_dup, "text/csv"))],
    )
    batch_b = up_b.json()["batch"]["id"]
    file_b = up_b.json()["batch"]["files"][0]["id"]
    client.put(f"/api/v1/imports/files/{file_b}/mapping", headers=headers_b, json=po_mapping)
    val_b = client.post(f"/api/v1/imports/batches/{batch_b}/validate", headers=headers_b).json()
    assert val_b["valid_rows"] == 2
    assert val_b["conflict_rows"] == 0


def test_concurrent_batch_validation_only_one_wins(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="conc_u", email="conc@example.com"
    )
    ws = _create_workspace_with_member(
        db_session, name="WS Conc", slug="ws-conc", user=user, role=WorkspaceRole.ANALYST
    )
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)}

    csv_rows = ["po_number,vendor_name_raw,currency,total_amount,order_date\n"]
    for i in range(1, 6):
        csv_rows.append(f"PO-{i:03d},Acme,USD,100.00,2026-12-01\n")

    up = client.post(
        "/api/v1/imports/batches",
        headers=headers,
        data={"document_type": "purchase_order"},
        files=[("files", ("conc.csv", "".join(csv_rows).encode("utf-8"), "text/csv"))],
    )
    batch_id = up.json()["batch"]["id"]
    file_id = up.json()["batch"]["files"][0]["id"]
    client.put(
        f"/api/v1/imports/files/{file_id}/mapping",
        headers=headers,
        json={
            "header_row_number": 1,
            "field_mappings": {
                "po_number": "po_number",
                "vendor_name_raw": "vendor_name_raw",
                "currency": "currency",
                "total_amount": "total_amount",
                "order_date": "order_date",
            },
        },
    )

    barrier = threading.Barrier(2)
    original_claim = ValidationRepository.claim_batch_for_validation

    def synchronized_claim(self, db, *, workspace_id, batch_id, started_at):
        barrier.wait(timeout=5)
        return original_claim(
            self,
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            started_at=started_at,
        )

    monkeypatch.setattr(ValidationRepository, "claim_batch_for_validation", synchronized_claim)

    def send_validate():
        with TestClient(client.app) as thread_client:
            return thread_client.post(
                f"/api/v1/imports/batches/{batch_id}/validate",
                headers=headers,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(send_validate)
        f2 = pool.submit(send_validate)
        r1 = f1.result()
        r2 = f2.result()

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409], (r1.text, r2.text)

    loser = r1 if r1.status_code == 409 else r2
    assert loser.json()["error"]["code"] == "INVALID_BATCH_STATUS"

    detail = client.get(f"/api/v1/imports/batches/{batch_id}", headers=headers).json()
    assert detail["status"] == "validated"
    assert detail["total_rows"] == 5
    assert detail["valid_rows"] == 5

    db_session.expire_all()
    rec_count = db_session.scalars(
        select(ImportRecord).where(ImportRecord.import_batch_id == uuid.UUID(batch_id))
    ).all()
    assert len(rec_count) == 5


def test_partial_chunk_failure_and_retry_with_over_500_rows(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    user, token = _create_user_and_login(
        client, db_session, username="chunk_u", email="chunk@example.com"
    )
    ws = _create_workspace_with_member(
        db_session, name="WS Chunk", slug="ws-chunk", user=user, role=WorkspaceRole.ANALYST
    )
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-ID": str(ws.id)}

    csv_lines = ["po_number,vendor_name_raw,currency,total_amount,order_date\n"]
    for i in range(1, 511):
        csv_lines.append(f"PO-{i:04d},Acme,USD,100.00,2026-12-01\n")

    up = client.post(
        "/api/v1/imports/batches",
        headers=headers,
        data={"document_type": "purchase_order"},
        files=[("files", ("large_pos.csv", "".join(csv_lines).encode("utf-8"), "text/csv"))],
    )
    batch_id = up.json()["batch"]["id"]
    file_id = up.json()["batch"]["files"][0]["id"]
    client.put(
        f"/api/v1/imports/files/{file_id}/mapping",
        headers=headers,
        json={
            "header_row_number": 1,
            "field_mappings": {
                "po_number": "po_number",
                "vendor_name_raw": "vendor_name_raw",
                "currency": "currency",
                "total_amount": "total_amount",
                "order_date": "order_date",
            },
        },
    )

    original_persist_chunk = ValidationService._persist_chunk
    chunk_calls = 0

    def fail_on_second_chunk(self, db, **kwargs):
        nonlocal chunk_calls
        chunk_calls += 1
        if chunk_calls == 2:
            raise RuntimeError("Simulated fatal failure on second chunk")
        return original_persist_chunk(self, db, **kwargs)

    monkeypatch.setattr(ValidationService, "_persist_chunk", fail_on_second_chunk)

    with pytest.raises(RuntimeError, match="Simulated fatal failure on second chunk"):
        client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers)

    db_session.expire_all()
    batch_after_fail = db_session.get(ImportBatch, uuid.UUID(batch_id))
    assert batch_after_fail is not None
    assert batch_after_fail.status == ImportBatchStatus.FAILED
    partial_records = db_session.scalars(
        select(ImportRecord).where(ImportRecord.import_batch_id == uuid.UUID(batch_id))
    ).all()
    assert len(partial_records) == 500

    fail_audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.workspace_id == ws.id,
            SecurityAuditLog.event_type == "import.batch_validation_failed",
        )
    )
    assert fail_audit is not None

    monkeypatch.setattr(ValidationService, "_persist_chunk", original_persist_chunk)
    retry_res = client.post(f"/api/v1/imports/batches/{batch_id}/validate", headers=headers)
    assert retry_res.status_code == 200, retry_res.text
    retry_data = retry_res.json()
    assert retry_data["status"] == "validated"
    assert retry_data["total_rows"] == 510
    assert retry_data["valid_rows"] == 510

    db_session.expire_all()
    final_records = db_session.scalars(
        select(ImportRecord).where(ImportRecord.import_batch_id == uuid.UUID(batch_id))
    ).all()
    assert len(final_records) == 510

    success_audit = db_session.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.workspace_id == ws.id,
            SecurityAuditLog.event_type == "import.batch_validated",
        )
    )
    assert success_audit is not None
