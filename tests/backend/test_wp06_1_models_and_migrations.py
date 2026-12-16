"""PostgreSQL tests for M03 WP-06.1 linking, change-set, and vendor-resolution models."""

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
    ChangeSetStatus,
    DocumentChangeSet,
    DocumentChangeSetRecord,
    DocumentLinkHistory,
    DocumentLinkMethod,
    DocumentLinkSource,
    DocumentLinkState,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDirection,
    FinancialDocumentType,
    GoodsReceipt,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    Invoice,
    InvoiceGoodsReceiptLink,
    InvoiceSubtype,
    Payment,
    PurchaseOrder,
    StorageProvider,
    User,
    Vendor,
    VendorAlias,
    VendorResolutionCase,
    VendorResolutionCaseRecord,
    VendorResolutionStatus,
    Workspace,
)

_ALLOWED_SCHEMES = {"postgresql", "postgresql+psycopg"}
_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_DATABASES = {"rootcause_wp06_test", "rootcause_test"}

EXPECTED_WP06_TABLES = {
    "vendor_aliases",
    "vendor_resolution_cases",
    "vendor_resolution_case_records",
    "invoice_goods_receipt_links",
    "document_link_states",
    "document_link_history",
    "document_change_sets",
    "document_change_set_records",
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
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(pg_engine) -> Session:
    connection = pg_engine.connect()
    transaction = connection.begin()
    session_factory = sessionmaker(bind=connection, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _seed_workspace_context(session: Session, suffix: str) -> dict[str, object]:
    user = User(
        username=f"wp06_user_{suffix}",
        email=f"wp06_{suffix}@example.com",
        password_hash="argon2id$test",
        full_name="WP06 Test User",
    )
    session.add(user)
    session.flush()

    ws = Workspace(
        name=f"WP06 Workspace {suffix}",
        slug=f"wp06-ws-{suffix}-{uuid.uuid4().hex[:6]}",
        created_by_user_id=user.id,
    )
    session.add(ws)
    session.flush()

    vendor = Vendor(
        workspace_id=ws.id,
        vendor_code=f"V-{suffix}",
        canonical_name=f"Acme Corp {suffix}",
        normalized_name=f"acme corp {suffix}",
    )
    session.add(vendor)
    session.flush()

    batch = ImportBatch(
        workspace_id=ws.id,
        uploaded_by_user_id=user.id,
        document_type=FinancialDocumentType.INVOICE,
        status=ImportBatchStatus.VALIDATED,
    )
    session.add(batch)
    session.flush()

    imp_file = ImportFile(
        workspace_id=ws.id,
        import_batch_id=batch.id,
        original_filename=f"invoices_{suffix}.csv",
        content_type="text/csv",
        file_size_bytes=128,
        file_hash=uuid.uuid4().hex * 2,
        storage_provider=StorageProvider.LOCAL,
        storage_key=f"imports/{ws.id}/{uuid.uuid4().hex}.csv",
    )
    session.add(imp_file)
    session.flush()

    records: list[ImportRecord] = []
    for idx in range(1, 5):
        rec = ImportRecord(
            workspace_id=ws.id,
            import_batch_id=batch.id,
            import_file_id=imp_file.id,
            row_number=idx,
            raw_payload={"row": idx},
            normalized_payload={"row": idx},
            row_hash=uuid.uuid4().hex * 2,
            status=ImportRecordStatus.VALID,
        )
        records.append(rec)
    session.add_all(records)
    session.flush()

    po = PurchaseOrder(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=records[0].id,
        po_number=f"PO-{suffix}",
        vendor_name_raw=vendor.canonical_name,
        currency="USD",
        total_amount=Decimal("100.00"),
        order_date=date(2026, 1, 1),
    )
    gr = GoodsReceipt(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=records[1].id,
        gr_number=f"GR-{suffix}",
        po_number_ref=f"PO-{suffix}",
        vendor_name_raw=vendor.canonical_name,
        receipt_date=date(2026, 1, 5),
    )
    inv = Invoice(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=records[2].id,
        invoice_number=f"INV-{suffix}",
        document_subtype=InvoiceSubtype.STANDARD_INVOICE,
        financial_direction=FinancialDirection.DEBIT,
        po_number_ref=f"PO-{suffix}",
        gr_number_ref=f"GR-{suffix}",
        vendor_name_raw=vendor.canonical_name,
        currency="USD",
        total_amount=Decimal("100.00"),
        invoice_date=date(2026, 1, 10),
    )
    session.add_all([po, gr, inv])
    session.flush()

    pay = Payment(
        workspace_id=ws.id,
        vendor_id=vendor.id,
        import_batch_id=batch.id,
        import_record_id=records[3].id,
        payment_reference=f"PAY-{suffix}",
        invoice_number_ref=f"INV-{suffix}",
        vendor_name_raw=vendor.canonical_name,
        currency="USD",
        amount=Decimal("100.00"),
        payment_date=date(2026, 1, 15),
    )
    session.add(pay)
    session.flush()

    return {
        "user": user,
        "workspace": ws,
        "vendor": vendor,
        "batch": batch,
        "records": records,
        "po": po,
        "gr": gr,
        "inv": inv,
        "pay": pay,
    }


def test_wp06_migration_upgrade_downgrade_reupgrade(pg_engine) -> None:
    db_url = _require_isolated_test_db_url()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    inspector = inspect(pg_engine)
    assert EXPECTED_WP06_TABLES.issubset(set(inspector.get_table_names()))
    inv_indexes = {idx["name"] for idx in inspector.get_indexes("invoices")}
    assert "ix_invoices_workspace_gr_ref" in inv_indexes

    command.downgrade(cfg, "d3575a27d1ff")
    inspector_after_down = inspect(pg_engine)
    remaining = set(inspector_after_down.get_table_names())
    assert EXPECTED_WP06_TABLES.isdisjoint(remaining)

    command.upgrade(cfg, "head")
    inspector_after_up = inspect(pg_engine)
    assert EXPECTED_WP06_TABLES.issubset(set(inspector_after_up.get_table_names()))


def test_revision_number_defaults_on_all_four_headers(db_session: Session) -> None:
    ctx = _seed_workspace_context(db_session, "rev")
    assert ctx["po"].revision_number == 1
    assert ctx["gr"].revision_number == 1
    assert ctx["inv"].revision_number == 1
    assert ctx["pay"].revision_number == 1


def test_vendor_alias_workspace_uniqueness(db_session: Session) -> None:
    ctx1 = _seed_workspace_context(db_session, "va1")
    ctx2 = _seed_workspace_context(db_session, "va2")

    alias1 = VendorAlias(
        workspace_id=ctx1["workspace"].id,
        vendor_id=ctx1["vendor"].id,
        alias_name="Acme Corp.",
        normalized_alias="acme corp",
        created_by_user_id=ctx1["user"].id,
    )
    alias_other_ws = VendorAlias(
        workspace_id=ctx2["workspace"].id,
        vendor_id=ctx2["vendor"].id,
        alias_name="Acme Corp.",
        normalized_alias="acme corp",
        created_by_user_id=ctx2["user"].id,
    )
    db_session.add_all([alias1, alias_other_ws])
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                VendorAlias(
                    workspace_id=ctx1["workspace"].id,
                    vendor_id=ctx1["vendor"].id,
                    alias_name="ACME CORP",
                    normalized_alias="acme corp",
                    created_by_user_id=ctx1["user"].id,
                )
            )
            db_session.flush()


def test_cross_workspace_relationships_rejected(db_session: Session) -> None:
    ctx1 = _seed_workspace_context(db_session, "cw1")
    ctx2 = _seed_workspace_context(db_session, "cw2")

    # Cross-workspace InvoiceGoodsReceiptLink
    with db_session.begin_nested():
        db_session.add(
            InvoiceGoodsReceiptLink(
                workspace_id=ctx1["workspace"].id,
                invoice_id=ctx1["inv"].id,
                goods_receipt_id=ctx2["gr"].id,
                link_source=DocumentLinkSource.MANUAL,
                linked_by_user_id=ctx1["user"].id,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Cross-workspace VendorAlias
    with db_session.begin_nested():
        db_session.add(
            VendorAlias(
                workspace_id=ctx1["workspace"].id,
                vendor_id=ctx2["vendor"].id,
                alias_name="Wrong WS",
                normalized_alias="wrong ws",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Cross-workspace DocumentLinkState target
    with db_session.begin_nested():
        db_session.add(
            DocumentLinkState(
                workspace_id=ctx1["workspace"].id,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=ctx1["gr"].id,
                target_purchase_order_id=ctx2["po"].id,
                external_reference="PO-cw2",
                status=DocumentLinkStatus.MATCHED,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()


def test_document_link_state_and_history_check_constraints_and_uniqueness(
    db_session: Session,
) -> None:
    ctx = _seed_workspace_context(db_session, "dls")

    # Valid unmatched GR -> PO state
    state = DocumentLinkState(
        workspace_id=ctx["workspace"].id,
        link_type=DocumentLinkType.GR_TO_PO,
        goods_receipt_id=ctx["gr"].id,
        external_reference="PO-MISSING",
        status=DocumentLinkStatus.UNMATCHED,
    )
    db_session.add(state)
    db_session.flush()

    # Duplicate logical GR -> PO state rejected even with NULL target FKs
    with db_session.begin_nested():
        db_session.add(
            DocumentLinkState(
                workspace_id=ctx["workspace"].id,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=ctx["gr"].id,
                external_reference="PO-MISSING",
                status=DocumentLinkStatus.AMBIGUOUS,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Contradictory source FKs (both gr and invoice populated)
    with db_session.begin_nested():
        db_session.add(
            DocumentLinkState(
                workspace_id=ctx["workspace"].id,
                link_type=DocumentLinkType.INVOICE_TO_PO,
                goods_receipt_id=ctx["gr"].id,
                invoice_id=ctx["inv"].id,
                status=DocumentLinkStatus.UNMATCHED,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Matched state without required target FK
    with db_session.begin_nested():
        db_session.add(
            DocumentLinkState(
                workspace_id=ctx["workspace"].id,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=ctx["pay"].id,
                status=DocumentLinkStatus.MATCHED,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Unmatched state with non-null target FK
    with db_session.begin_nested():
        db_session.add(
            DocumentLinkState(
                workspace_id=ctx["workspace"].id,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=ctx["pay"].id,
                target_invoice_id=ctx["inv"].id,
                status=DocumentLinkStatus.UNMATCHED,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Append-only history allows multiple entries for the same source document
    h1 = DocumentLinkHistory(
        workspace_id=ctx["workspace"].id,
        link_type=DocumentLinkType.GR_TO_PO,
        goods_receipt_id=ctx["gr"].id,
        original_reference="PO-dls",
        previous_status=None,
        new_status=DocumentLinkStatus.UNMATCHED,
        matching_method=DocumentLinkMethod.EXACT_REF,
    )
    h2 = DocumentLinkHistory(
        workspace_id=ctx["workspace"].id,
        link_type=DocumentLinkType.GR_TO_PO,
        goods_receipt_id=ctx["gr"].id,
        target_purchase_order_id=ctx["po"].id,
        original_reference="PO-dls",
        previous_status=DocumentLinkStatus.UNMATCHED,
        new_status=DocumentLinkStatus.MATCHED,
        matching_method=DocumentLinkMethod.BACK_LINK,
    )
    db_session.add_all([h1, h2])
    db_session.flush()


def test_invoice_gr_link_duplicate_prevented(db_session: Session) -> None:
    ctx = _seed_workspace_context(db_session, "igr")
    link = InvoiceGoodsReceiptLink(
        workspace_id=ctx["workspace"].id,
        invoice_id=ctx["inv"].id,
        goods_receipt_id=ctx["gr"].id,
        link_source=DocumentLinkSource.AUTO,
    )
    db_session.add(link)
    db_session.flush()

    with db_session.begin_nested():
        db_session.add(
            InvoiceGoodsReceiptLink(
                workspace_id=ctx["workspace"].id,
                invoice_id=ctx["inv"].id,
                goods_receipt_id=ctx["gr"].id,
                link_source=DocumentLinkSource.MANUAL,
                linked_by_user_id=ctx["user"].id,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()


def test_change_set_and_vendor_resolution_case_associations(db_session: Session) -> None:
    ctx = _seed_workspace_context(db_session, "cs")
    records = ctx["records"]

    cs = DocumentChangeSet(
        workspace_id=ctx["workspace"].id,
        import_batch_id=ctx["batch"].id,
        document_type=FinancialDocumentType.INVOICE,
        invoice_id=ctx["inv"].id,
        base_revision_number=1,
        status=ChangeSetStatus.PENDING,
        original_snapshot_json={"total_amount": "100.00"},
        proposed_snapshot_json={"total_amount": "120.00"},
        diff_summary_json={"total_amount": {"old": "100.00", "new": "120.00"}},
    )
    db_session.add(cs)
    db_session.flush()

    cs_rec = DocumentChangeSetRecord(
        workspace_id=ctx["workspace"].id,
        change_set_id=cs.id,
        import_record_id=records[0].id,
    )
    db_session.add(cs_rec)
    db_session.flush()

    # Duplicate pending change set for the same invoice rejected
    with db_session.begin_nested():
        db_session.add(
            DocumentChangeSet(
                workspace_id=ctx["workspace"].id,
                import_batch_id=ctx["batch"].id,
                document_type=FinancialDocumentType.INVOICE,
                invoice_id=ctx["inv"].id,
                base_revision_number=1,
                status=ChangeSetStatus.PENDING,
                original_snapshot_json={},
                proposed_snapshot_json={},
                diff_summary_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Invalid typed target FK (payment_id set for invoice change set)
    with db_session.begin_nested():
        db_session.add(
            DocumentChangeSet(
                workspace_id=ctx["workspace"].id,
                import_batch_id=ctx["batch"].id,
                document_type=FinancialDocumentType.INVOICE,
                payment_id=ctx["pay"].id,
                base_revision_number=1,
                status=ChangeSetStatus.PENDING,
                original_snapshot_json={},
                proposed_snapshot_json={},
                diff_summary_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()

    # VendorResolutionCase with pending status and associated ImportRecord
    vcase = VendorResolutionCase(
        workspace_id=ctx["workspace"].id,
        import_batch_id=ctx["batch"].id,
        vendor_code_raw="V-999",
        vendor_name_raw="Acme Global",
        ambiguity_reason="Multiple candidate vendors matched normalized name.",
        candidate_vendor_ids_json=[str(ctx["vendor"].id)],
        status=VendorResolutionStatus.PENDING,
    )
    db_session.add(vcase)
    db_session.flush()

    vcase_rec = VendorResolutionCaseRecord(
        workspace_id=ctx["workspace"].id,
        resolution_case_id=vcase.id,
        import_record_id=records[1].id,
    )
    db_session.add(vcase_rec)
    db_session.flush()

    # Resolved vendor case without resolved_vendor_id rejected
    with db_session.begin_nested():
        db_session.add(
            VendorResolutionCase(
                workspace_id=ctx["workspace"].id,
                import_batch_id=ctx["batch"].id,
                vendor_name_raw="Acme",
                ambiguity_reason="Ambiguous",
                status=VendorResolutionStatus.RESOLVED,
            )
        )
        with pytest.raises(IntegrityError):
            db_session.flush()


def test_restrict_deletion_protects_financial_and_audit_history(
    db_session: Session,
) -> None:
    ctx = _seed_workspace_context(db_session, "restrict")

    alias = VendorAlias(
        workspace_id=ctx["workspace"].id,
        vendor_id=ctx["vendor"].id,
        alias_name="Acme Alias",
        normalized_alias="acme alias",
    )
    link = InvoiceGoodsReceiptLink(
        workspace_id=ctx["workspace"].id,
        invoice_id=ctx["inv"].id,
        goods_receipt_id=ctx["gr"].id,
        link_source=DocumentLinkSource.AUTO,
    )
    history = DocumentLinkHistory(
        workspace_id=ctx["workspace"].id,
        link_type=DocumentLinkType.GR_TO_PO,
        goods_receipt_id=ctx["gr"].id,
        target_purchase_order_id=ctx["po"].id,
        original_reference="PO-restrict",
        previous_status=None,
        new_status=DocumentLinkStatus.MATCHED,
        matching_method=DocumentLinkMethod.EXACT_REF,
    )
    db_session.add_all([alias, link, history])
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                text("DELETE FROM vendors WHERE id = :id"),
                {"id": ctx["vendor"].id},
            )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                text("DELETE FROM purchase_orders WHERE id = :id"),
                {"id": ctx["po"].id},
            )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                text("DELETE FROM invoices WHERE id = :id"),
                {"id": ctx["inv"].id},
            )
