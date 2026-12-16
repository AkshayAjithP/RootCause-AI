"""Unit and PostgreSQL integration tests for M03 WP-04 Data Normalization Engine."""

from __future__ import annotations

import io
import os
import sys
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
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
    ImportRecord,
    User,
    ValidationIssue,
    Workspace,
    WorkspaceMembership,
    WorkspaceRole,
)
from app.services.normalization.currency import normalize_currency  # noqa: E402
from app.services.normalization.dates import normalize_date  # noqa: E402
from app.services.normalization.engine import compute_row_hash, normalize_row  # noqa: E402
from app.services.normalization.numbers import normalize_decimal, normalize_integer  # noqa: E402
from app.services.normalization.text import (  # noqa: E402
    normalize_document_subtype,
    normalize_identifier,
    normalize_text,
)
from app.services.parsers.csv_parser import iter_csv_rows  # noqa: E402
from app.services.parsers.models import ParsedRow  # noqa: E402
from app.services.parsers.xlsx_parser import iter_xlsx_rows  # noqa: E402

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
                "TRUNCATE TABLE validation_issues, import_records, import_files, import_batches, "
                "column_mappings, security_audit_logs, auth_sessions, workspace_memberships, "
                "workspaces, users RESTART IDENTITY CASCADE"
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
            "wp04-test-secret-key-at-least-32-characters-long",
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


# ---------------------------------------------------------------------------
# WP-04.1 Unit tests: Type Normalizers
# ---------------------------------------------------------------------------


def test_date_normalization_and_ambiguity():
    assert normalize_date("2026-12-16")[0] == date(2026, 12, 16)
    assert normalize_date("2026-12-01T00:00:00")[0] == date(2026, 12, 1)
    assert normalize_date("25-Dec-2026")[0] == date(2026, 12, 25)
    assert normalize_date("25/12/2026")[0] == date(2026, 12, 25)
    assert normalize_date("12/25/2026")[0] == date(2026, 12, 25)
    assert normalize_date("05/05/2026")[0] == date(2026, 5, 5)

    val, status, code, _, _ = normalize_date("03/04/2026")
    assert val is None and status == "ambiguous" and code == "AMBIGUOUS_DATE"

    # Explicit hint resolves ambiguity
    val_dmy, status_dmy, _, _, _ = normalize_date("03/04/2026", date_format="%d/%m/%Y")
    assert val_dmy == date(2026, 4, 3) and status_dmy == "normalized"

    assert normalize_date("31/02/2026")[2] == "INVALID_DATE"
    assert normalize_date("   ")[1] == "empty"


def test_decimal_and_integer_normalization_precision_and_ambiguity():
    val, status, _, _, _ = normalize_decimal("1,234.5678")
    assert val == Decimal("1234.5678") and status == "normalized"

    eu_val, eu_status, _, _, _ = normalize_decimal("1.234,56")
    assert eu_val == Decimal("1234.56") and eu_status == "normalized"

    neg_val, neg_status, _, _, _ = normalize_decimal("(450.25)")
    assert neg_val == Decimal("-450.25") and neg_status == "normalized"

    # Ambiguous 3-digit single separator under auto
    assert normalize_decimal("1,250")[2] == "AMBIGUOUS_NUMBER_FORMAT"
    assert normalize_decimal("1.250")[2] == "AMBIGUOUS_NUMBER_FORMAT"

    # Explicit hints resolve ambiguity
    assert normalize_decimal("1,250", decimal_format="dot_decimal")[0] == Decimal("1250")
    assert normalize_decimal("1,250", decimal_format="comma_decimal")[0] == Decimal("1.250")

    # Precision > 4 decimals or integer >= 10^14 rejected without silent rounding
    assert normalize_decimal("10.12345")[2] == "PRECISION_EXCEEDED"
    assert normalize_decimal("999999999999999.00")[2] == "NUMERIC_OVERFLOW"
    assert normalize_decimal("NaN")[2] == "MALFORMED_NUMBER"

    assert normalize_integer("12")[0] == 12
    assert normalize_integer("12.5")[2] == "INVALID_INTEGER"


def test_currency_identifier_text_and_subtype_normalization():
    assert normalize_currency(" usd ")[0] == "USD"
    assert normalize_currency("US$")[0] == "USD"
    assert normalize_currency("₹")[0] == "INR"
    assert normalize_currency("€")[0] == "EUR"
    assert normalize_currency("$")[2] == "AMBIGUOUS_CURRENCY_SYMBOL"
    assert normalize_currency("ZZZ")[2] == "UNSUPPORTED_CURRENCY"

    # Identifiers preserve leading zeros & punctuation
    assert normalize_identifier("  0004512-A  ")[0] == "0004512-A"
    assert normalize_text("  Acme   Corp  ")[0] == "Acme Corp"

    sub, status, _, _, _ = normalize_document_subtype("Credit Memo")
    assert sub == ("credit_note", "credit") and status == "normalized"
    sub_inv, _, _, _, _ = normalize_document_subtype("Invoice")
    assert sub_inv == ("standard_invoice", "debit")


# ---------------------------------------------------------------------------
# WP-04.2 Unit tests: Row Engine & Streaming Iterators (> 50 rows)
# ---------------------------------------------------------------------------


def test_row_normalization_engine_repeatability_and_unmapped_preservation():
    row_a = ParsedRow(
        source_row_number=2,
        cells={
            "Invoice No": "000123",
            "Subtype": "CN",
            "Vendor": "  Acme   Supplies ",
            "Curr": "US$",
            "Total": "1,500.25",
            "Date": "2026-12-05",
            "Department": "Finance",
        },
        raw_values=[],
    )
    row_b = ParsedRow(
        source_row_number=99,
        cells=dict(row_a.cells),
        raw_values=[],
    )
    mapping = {
        "invoice_number": "Invoice No",
        "document_subtype": "Subtype",
        "vendor_name_raw": "Vendor",
        "currency": "Curr",
        "total_amount": "Total",
        "invoice_date": "Date",
    }

    res_a = normalize_row(
        document_type=FinancialDocumentType.INVOICE,
        field_mappings=mapping,
        row=row_a,
    )
    res_b = normalize_row(
        document_type=FinancialDocumentType.INVOICE,
        field_mappings=mapping,
        row=row_b,
    )

    assert res_a.status == "normalized"
    assert res_a.normalized_payload["invoice_number"] == "000123"
    assert res_a.normalized_payload["document_subtype"] == "credit_note"
    assert res_a.normalized_payload["financial_direction"] == "credit"
    assert res_a.normalized_payload["vendor_name_raw"] == "Acme Supplies"
    assert res_a.normalized_payload["currency"] == "USD"
    assert res_a.normalized_payload["total_amount"] == "1500.25"
    assert res_a.normalized_payload["invoice_date"] == "2026-12-05"
    assert res_a.unmapped_raw == {"Department": "Finance"}
    # Row hash is deterministic and independent of physical row number
    assert res_a.row_hash == res_b.row_hash
    assert res_a.row_hash == compute_row_hash(
        {
            "invoice_number": "000123",
            "document_subtype": "CN",
            "vendor_name_raw": "  Acme   Supplies ",
            "currency": "US$",
            "total_amount": "1,500.25",
            "invoice_date": "2026-12-05",
        }
    )


def test_streaming_csv_and_xlsx_iterators_beyond_50_preview_limit():
    # 65 CSV rows with quoted multiline field
    csv_lines = ["po_no,notes\n"]
    for i in range(1, 66):
        if i == 1:
            csv_lines.append('"PO-001","line1\nline2"\n')
        else:
            csv_lines.append(f'"PO-{i:03d}","ok"\n')
    csv_rows = list(iter_csv_rows(io.BytesIO("".join(csv_lines).encode("utf-8")), header_row_number=1))
    assert len(csv_rows) == 65
    assert csv_rows[0].source_row_number == 2
    assert csv_rows[1].source_row_number == 4  # shifted by embedded newline

    # 65 XLSX rows
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "POs"
    ws.append(["po_no", "amount"])
    for i in range(1, 66):
        ws.append([f"PO-{i:03d}", i * 10])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_rows = list(iter_xlsx_rows(io.BytesIO(buf.getvalue()), header_row_number=1, worksheet_name="POs"))
    assert len(xlsx_rows) == 65
    assert xlsx_rows[-1].source_row_number == 66


# ---------------------------------------------------------------------------
# WP-04.3 Integration tests: Normalization Preview API, Isolation & Boundaries
# ---------------------------------------------------------------------------


def test_normalize_preview_api_hints_rbac_isolation_and_no_persistence(
    client: TestClient,
    db_session: Session,
):
    analyst, analyst_token = _create_user_and_login(
        client, db_session, username="norm_analyst", email="norm_analyst@example.com"
    )
    reviewer, reviewer_token = _create_user_and_login(
        client, db_session, username="norm_reviewer", email="norm_reviewer@example.com"
    )
    super_u, super_token = _create_user_and_login(
        client, db_session, username="norm_super", email="norm_super@example.com", is_super_admin=True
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
        b"po_number,vendor_name,currency,total_amount,order_date,extra\n"
        b'00099,  Acme   Co ,USD,"1,250",03/04/2026,keep_me\n'
    )
    up = client.post(
        "/api/v1/imports/batches",
        headers=headers_a,
        data={"document_type": "purchase_order"},
        files=[("files", ("pos.csv", csv_payload, "text/csv"))],
    )
    assert up.status_code == 201
    batch_id = up.json()["batch"]["id"]
    file_id = up.json()["batch"]["files"][0]["id"]

    # Unmapped file rejected with 400 FILE_NOT_MAPPED
    unmapped = client.post(f"/api/v1/imports/files/{file_id}/normalize-preview", headers=headers_a)
    assert unmapped.status_code == 400
    assert unmapped.json()["error"]["code"] == "FILE_NOT_MAPPED"

    # Save mapping
    save_map = client.put(
        f"/api/v1/imports/files/{file_id}/mapping",
        headers=headers_a,
        json={
            "header_row_number": 1,
            "field_mappings": {
                "po_number": "po_number",
                "vendor_name_raw": "vendor_name",
                "currency": "currency",
                "total_amount": "total_amount",
                "order_date": "order_date",
            },
        },
    )
    assert save_map.status_code == 200

    # Auto mode flags ambiguous date & ambiguous 1,250
    auto_res = client.post(f"/api/v1/imports/files/{file_id}/normalize-preview", headers=headers_rev)
    assert auto_res.status_code == 200, auto_res.text
    auto_data = auto_res.json()
    assert auto_data["failed_row_count"] == 1
    assert auto_data["field_issue_count"] == 2
    assert "storage_key" not in auto_res.text

    # Explicit hints resolve both ambiguities
    hint_res = client.post(
        f"/api/v1/imports/files/{file_id}/normalize-preview",
        headers=headers_a,
        json={"date_format": "%d/%m/%Y", "decimal_format": "dot_decimal"},
    )
    assert hint_res.status_code == 200
    hint_data = hint_res.json()
    assert hint_data["normalized_row_count"] == 1
    assert hint_data["failed_row_count"] == 0
    fields_by_name = {f["canonical_field"]: f for f in hint_data["rows"][0]["fields"]}
    assert fields_by_name["po_number"]["normalized_value"] == "00099"
    assert fields_by_name["total_amount"]["normalized_value"] == "1250"
    assert fields_by_name["order_date"]["normalized_value"] == "2026-04-03"
    assert hint_data["rows"][0]["unmapped_raw"] == {"extra": "keep_me"}

    # Cross-workspace isolation -> 404
    assert client.post(f"/api/v1/imports/files/{file_id}/normalize-preview", headers=headers_b).status_code == 404

    # Batch stays pending and zero ImportRecord / ValidationIssue rows created
    batch_obj = db_session.get(ImportBatch, uuid.UUID(batch_id))
    assert batch_obj is not None and batch_obj.status == ImportBatchStatus.PENDING
    assert db_session.scalar(select(ImportRecord)) is None
    assert db_session.scalar(select(ValidationIssue)) is None
