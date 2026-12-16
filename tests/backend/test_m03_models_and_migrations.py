"""PostgreSQL tests for M03 WP-01 financial/import models, constraints, and migrations."""

import os
import sys
import uuid
from datetime import date
from decimal import Decimal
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
    DocumentChangeType,
    FinancialDirection,
    FinancialDocumentRevision,
    FinancialDocumentType,
    GoodsReceipt,
    GoodsReceiptLine,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    Invoice,
    InvoiceLine,
    InvoiceSubtype,
    Payment,
    PurchaseOrder,
    PurchaseOrderLine,
    StorageProvider,
    User,
    ValidationIssue,
    ValidationSeverity,
    Vendor,
    Workspace,
)

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}

EXPECTED_M03_TABLES = {
    "vendors",
    "column_mappings",
    "import_batches",
    "import_files",
    "import_records",
    "validation_issues",
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "invoices",
    "invoice_lines",
    "payments",
    "financial_document_revisions",
}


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
        command.downgrade(cfg, "18169d6adf2b")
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
                "TRUNCATE TABLE financial_document_revisions, payments, invoice_lines, invoices, goods_receipt_lines, "
                "goods_receipts, purchase_order_lines, purchase_orders, validation_issues, "
                "import_records, import_files, import_batches, column_mappings, vendors, "
                "security_audit_logs, password_reset_tokens, auth_sessions, "
                "workspace_invitations, workspace_memberships, workspaces, users "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        yield session
    finally:
        session.rollback()
        session.close()


def _seed_workspace_and_batch(
    db: Session,
    *,
    suffix: str,
    doc_type: FinancialDocumentType = FinancialDocumentType.PURCHASE_ORDER,
) -> tuple[User, Workspace, Vendor, ImportBatch, ImportFile]:
    user = User(
        username=f"m03_user_{suffix}",
        email=f"m03_{suffix}@example.com",
        full_name=f"M03 User {suffix}",
        password_hash="argon2id$placeholder",
    )
    db.add(user)
    db.flush()

    ws = Workspace(
        name=f"M03 Workspace {suffix}",
        slug=f"m03-ws-{suffix}-{uuid.uuid4().hex[:6]}",
        created_by_user_id=user.id,
    )
    db.add(ws)
    db.flush()

    vendor = Vendor(
        workspace_id=ws.id,
        vendor_code=f"V-{suffix}",
        canonical_name=f"Vendor {suffix} Ltd",
        normalized_name=f"vendor {suffix} ltd",
    )
    batch = ImportBatch(
        workspace_id=ws.id,
        uploaded_by_user_id=user.id,
        document_type=doc_type,
        status=ImportBatchStatus.IMPORTING,
    )
    db.add_all([vendor, batch])
    db.flush()

    imp_file = ImportFile(
        workspace_id=ws.id,
        import_batch_id=batch.id,
        original_filename=f"{suffix}.csv",
        content_type="text/csv",
        file_size_bytes=256,
        file_hash="a" * 64,
        storage_provider=StorageProvider.LOCAL,
        storage_key=f"workspaces/{ws.id}/imports/{batch.id}/file.csv",
    )
    db.add(imp_file)
    db.flush()
    return user, ws, vendor, batch, imp_file


def _add_record(
    db: Session,
    *,
    ws_id: uuid.UUID,
    batch_id: uuid.UUID,
    file_id: uuid.UUID,
    row_number: int,
    row_hash_char: str = "b",
) -> ImportRecord:
    rec = ImportRecord(
        workspace_id=ws_id,
        import_batch_id=batch_id,
        import_file_id=file_id,
        row_number=row_number,
        row_hash=row_hash_char * 64,
        raw_payload={"row": row_number},
        status=ImportRecordStatus.PERSISTED,
    )
    db.add(rec)
    db.flush()
    return rec


def test_m03_migration_upgrade_and_downgrade(pg_engine) -> None:
    inspector = inspect(pg_engine)
    assert EXPECTED_M03_TABLES.issubset(set(inspector.get_table_names()))

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with pg_engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "18169d6adf2b")
        tables_after_downgrade = set(inspect(conn).get_table_names())
        assert EXPECTED_M03_TABLES.isdisjoint(tables_after_downgrade)
        command.upgrade(cfg, "head")
        tables_after_reupgrade = set(inspect(conn).get_table_names())
        assert EXPECTED_M03_TABLES.issubset(tables_after_reupgrade)
        conn.commit()


def test_decimal_precision_and_leading_zero_preservation(db_session: Session) -> None:
    _, ws, vendor, batch, imp_file = _seed_workspace_and_batch(db_session, suffix="dec")
    r1 = _add_record(db_session, ws_id=ws.id, batch_id=batch.id, file_id=imp_file.id, row_number=1)
    r2 = _add_record(db_session, ws_id=ws.id, batch_id=batch.id, file_id=imp_file.id, row_number=2, row_hash_char="c")

    precise_total = Decimal("12345678901234.5678")
    po = PurchaseOrder(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=r1.id,
        po_number="0004512",
        vendor_code_raw="00991",
        vendor_name_raw="Vendor dec Ltd",
        currency="USD",
        total_amount=precise_total,
        tax_amount=Decimal("100.1234"),
        order_date=date(2026, 12, 1),
    )
    db_session.add(po)
    db_session.flush()

    line1 = PurchaseOrderLine(
        workspace_id=ws.id,
        purchase_order_id=po.id,
        import_batch_id=batch.id,
        import_record_id=r1.id,
        line_number=1,
        item_reference="000SKU-1",
        description="Line 1",
        quantity=Decimal("2.5000"),
        unit_of_measure="EA",
        unit_price=Decimal("100.2500"),
        line_total=Decimal("250.6250"),
    )
    line2 = PurchaseOrderLine(
        workspace_id=ws.id,
        purchase_order_id=po.id,
        import_batch_id=batch.id,
        import_record_id=r2.id,
        line_number=2,
        description="Line 2",
        quantity=Decimal("1.0000"),
        unit_price=Decimal("50.0000"),
        line_total=Decimal("50.0000"),
    )
    db_session.add_all([line1, line2])
    db_session.commit()
    db_session.expire_all()

    loaded = db_session.get(PurchaseOrder, po.id)
    assert loaded is not None
    assert loaded.po_number == "0004512"
    assert loaded.vendor_code_raw == "00991"
    assert loaded.total_amount == precise_total
    assert len(loaded.lines) == 2


def test_cross_workspace_composite_fk_rejected(db_session: Session) -> None:
    _, ws_a, vendor_a, batch_a, file_a = _seed_workspace_and_batch(db_session, suffix="a")
    _, ws_b, vendor_b, batch_b, file_b = _seed_workspace_and_batch(db_session, suffix="b")
    rec_a = _add_record(db_session, ws_id=ws_a.id, batch_id=batch_a.id, file_id=file_a.id, row_number=1)
    rec_b = _add_record(db_session, ws_id=ws_b.id, batch_id=batch_b.id, file_id=file_b.id, row_number=1)

    po_a = PurchaseOrder(
        workspace_id=ws_a.id,
        vendor_id=vendor_a.id,
        import_batch_id=batch_a.id,
        import_record_id=rec_a.id,
        po_number="PO-100",
        vendor_name_raw="Vendor a Ltd",
        currency="USD",
        total_amount=Decimal("100.0000"),
        order_date=date(2026, 12, 1),
    )
    db_session.add(po_a)
    db_session.flush()

    # Attempt to link Workspace B GoodsReceipt to Workspace A PurchaseOrder
    cross_gr = GoodsReceipt(
        workspace_id=ws_b.id,
        vendor_id=vendor_b.id,
        purchase_order_id=po_a.id,
        import_batch_id=batch_b.id,
        import_record_id=rec_b.id,
        gr_number="GR-200",
        vendor_name_raw="Vendor b Ltd",
        receipt_date=date(2026, 12, 2),
    )
    db_session.add(cross_gr)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_duplicate_file_hash_allowed_and_business_uniqueness_enforced(db_session: Session) -> None:
    _, ws, vendor, batch, imp_file = _seed_workspace_and_batch(db_session, suffix="dup")
    rec1 = _add_record(db_session, ws_id=ws.id, batch_id=batch.id, file_id=imp_file.id, row_number=1)

    # Duplicate file_hash in same workspace must succeed (warning-only policy)
    dup_file = ImportFile(
        workspace_id=ws.id,
        import_batch_id=batch.id,
        original_filename="dup_copy.csv",
        content_type="text/csv",
        file_size_bytes=256,
        file_hash=imp_file.file_hash,
        storage_provider=StorageProvider.LOCAL,
        storage_key=f"workspaces/{ws.id}/imports/{batch.id}/file2.csv",
    )
    issue = ValidationIssue(
        workspace_id=ws.id,
        import_batch_id=batch.id,
        import_record_id=None,
        severity=ValidationSeverity.WARNING,
        issue_code="DUPLICATE_FILE",
        message="Identical file hash already uploaded in this workspace.",
    )
    db_session.add_all([dup_file, issue])
    db_session.flush()

    # Duplicate (workspace_id, po_number) must fail
    po1 = PurchaseOrder(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec1.id,
        po_number="PO-DUP-1",
        vendor_name_raw="Vendor dup Ltd",
        currency="EUR",
        total_amount=Decimal("50.0000"),
        order_date=date(2026, 12, 1),
    )
    db_session.add(po1)
    db_session.flush()

    po2 = PurchaseOrder(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec1.id,
        po_number="PO-DUP-1",
        vendor_name_raw="Vendor dup Ltd",
        currency="EUR",
        total_amount=Decimal("60.0000"),
        order_date=date(2026, 12, 1),
    )
    db_session.add(po2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_credit_note_direction_partial_receipts_and_constraints(db_session: Session) -> None:
    _, ws, vendor, batch, imp_file = _seed_workspace_and_batch(
        db_session, suffix="inv", doc_type=FinancialDocumentType.INVOICE
    )
    rec = _add_record(db_session, ws_id=ws.id, batch_id=batch.id, file_id=imp_file.id, row_number=1)

    inv = Invoice(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        invoice_number="INV-001",
        document_subtype=InvoiceSubtype.STANDARD_INVOICE,
        financial_direction=FinancialDirection.DEBIT,
        vendor_name_raw="Vendor inv Ltd",
        currency="USD",
        total_amount=Decimal("500.0000"),
        invoice_date=date(2026, 12, 3),
    )
    credit_note = Invoice(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        invoice_number="INV-001",
        document_subtype=InvoiceSubtype.CREDIT_NOTE,
        financial_direction=FinancialDirection.CREDIT,
        vendor_name_raw="Vendor inv Ltd",
        currency="USD",
        total_amount=Decimal("100.0000"),
        invoice_date=date(2026, 12, 4),
    )
    db_session.add_all([inv, credit_note])
    db_session.flush()

    inv_line = InvoiceLine(
        workspace_id=ws.id,
        invoice_id=inv.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        line_number=1,
        description="Consulting",
        quantity=Decimal("1.0000"),
        unit_price=Decimal("500.0000"),
        line_total=Decimal("500.0000"),
    )
    payment = Payment(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        invoice_id=inv.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        payment_reference="PAY-001",
        invoice_number_ref="INV-001",
        vendor_name_raw="Vendor inv Ltd",
        currency="USD",
        amount=Decimal("400.0000"),
        payment_date=date(2026, 12, 5),
    )
    gr1 = GoodsReceipt(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        gr_number="GR-1",
        vendor_name_raw="Vendor inv Ltd",
        receipt_date=date(2026, 12, 2),
    )
    db_session.add_all([inv_line, payment, gr1])
    db_session.flush()

    gr_line = GoodsReceiptLine(
        workspace_id=ws.id,
        goods_receipt_id=gr1.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        line_number=1,
        received_quantity=Decimal("1.0000"),
        receipt_date=date(2026, 12, 2),
    )
    db_session.add(gr_line)
    db_session.commit()

    # Mismatched credit_note + debit direction must fail CheckConstraint
    bad_inv = Invoice(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=rec.id,
        invoice_number="INV-BAD",
        document_subtype=InvoiceSubtype.CREDIT_NOTE,
        financial_direction=FinancialDirection.DEBIT,
        vendor_name_raw="Vendor inv Ltd",
        currency="USD",
        total_amount=Decimal("10.0000"),
        invoice_date=date(2026, 12, 4),
    )
    db_session.add(bad_inv)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_document_provenance_revision_history_and_superseded_isolation(
    db_session: Session,
) -> None:
    user_a, ws_a, vendor_a, batch_a, file_a = _seed_workspace_and_batch(
        db_session, suffix="rev_a"
    )
    _, ws_b, _, batch_b, file_b = _seed_workspace_and_batch(db_session, suffix="rev_b")
    rec_1 = _add_record(db_session, ws_id=ws_a.id, batch_id=batch_a.id, file_id=file_a.id, row_number=1)
    rec_2 = _add_record(db_session, ws_id=ws_a.id, batch_id=batch_a.id, file_id=file_a.id, row_number=2, row_hash_char="c")
    rec_3 = _add_record(db_session, ws_id=ws_a.id, batch_id=batch_a.id, file_id=file_a.id, row_number=3, row_hash_char="d")
    rec_b = _add_record(db_session, ws_id=ws_b.id, batch_id=batch_b.id, file_id=file_b.id, row_number=1)

    po = PurchaseOrder(
        workspace_id=ws_a.id,
        vendor_id=vendor_a.id,
        import_batch_id=batch_a.id,
        import_record_id=rec_1.id,
        po_number="PO-REV-1",
        vendor_name_raw="Vendor rev_a Ltd",
        currency="USD",
        total_amount=Decimal("200.0000"),
        order_date=date(2026, 12, 1),
    )
    db_session.add(po)
    db_session.flush()

    rev1 = FinancialDocumentRevision(
        workspace_id=ws_a.id,
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        document_id=po.id,
        import_batch_id=batch_a.id,
        import_record_id=rec_1.id,
        revision_number=1,
        change_type=DocumentChangeType.CREATED,
        snapshot_json={"po_number": "PO-REV-1", "total_amount": "200.0000"},
    )
    rev1_line2 = FinancialDocumentRevision(
        workspace_id=ws_a.id,
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        document_id=po.id,
        import_batch_id=batch_a.id,
        import_record_id=rec_2.id,
        revision_number=1,
        change_type=DocumentChangeType.LINE_ADDED,
        snapshot_json={"line_number": 2},
    )
    rev2_confirmed = FinancialDocumentRevision(
        workspace_id=ws_a.id,
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        document_id=po.id,
        import_batch_id=batch_a.id,
        import_record_id=rec_3.id,
        revision_number=2,
        change_type=DocumentChangeType.CONFIRMED_UPDATE,
        snapshot_json={"po_number": "PO-REV-1", "total_amount": "250.0000"},
        confirmed_by_user_id=user_a.id,
    )
    db_session.add_all([rev1, rev1_line2, rev2_confirmed])
    db_session.commit()

    # Cross-workspace superseded_record_id must fail composite FK
    cross_rec = ImportRecord(
        workspace_id=ws_a.id,
        import_batch_id=batch_a.id,
        import_file_id=file_a.id,
        row_number=4,
        row_hash="e" * 64,
        raw_payload={"row": 4},
        status=ImportRecordStatus.CONFLICT_PENDING,
        superseded_record_id=rec_b.id,
    )
    db_session.add(cross_rec)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
