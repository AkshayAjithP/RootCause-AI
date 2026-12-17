"""PostgreSQL integration tests for M03 WP-06.3 Deterministic Linking & Back-Linking."""

from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import (  # noqa: E402
    DocumentLinkHistory,
    DocumentLinkMethod,
    DocumentLinkState,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
    GoodsReceipt,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    Invoice,
    InvoiceGoodsReceiptLink,
    Payment,
    PurchaseOrder,
    StorageProvider,
    User,
    Workspace,
)
from app.services.document_linking_service import DocumentLinkingService  # noqa: E402
from app.services.transaction_commit_service import TransactionCommitService  # noqa: E402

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
        pytest.fail("Refusing to run destructive tests on non-local host.")
    if (parsed.database or "") not in _ALLOWED_DATABASES:
        pytest.fail("Refusing to run destructive tests on unapproved database.")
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
def session_factory(pg_engine):
    return sessionmaker(bind=pg_engine, expire_on_commit=False)


def _create_user_and_workspace(db: Session, suffix: str) -> tuple[User, Workspace]:
    uid = uuid.uuid4().hex[:8]
    user = User(
        username=f"wp063_{suffix}_{uid}",
        email=f"wp063_{suffix}_{uid}@example.com",
        password_hash="argon2id$test",
        full_name="WP06.3 Test User",
    )
    db.add(user)
    db.flush()
    ws = Workspace(
        name=f"WP06.3 WS {suffix} {uid}",
        slug=f"wp063-ws-{suffix}-{uid}",
        created_by_user_id=user.id,
    )
    db.add(ws)
    db.flush()
    return user, ws


def _commit_rows(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user: User,
    document_type: FinancialDocumentType,
    rows: list[dict[str, Any]],
) -> None:
    batch = ImportBatch(
        workspace_id=workspace_id,
        uploaded_by_user_id=user.id,
        document_type=document_type,
        status=ImportBatchStatus.VALIDATED,
        total_rows=len(rows),
        valid_rows=len(rows),
    )
    db.add(batch)
    db.flush()

    imp_file = ImportFile(
        workspace_id=workspace_id,
        import_batch_id=batch.id,
        original_filename=f"{document_type.value}.csv",
        content_type="text/csv",
        file_size_bytes=256,
        file_hash=uuid.uuid4().hex * 2,
        storage_provider=StorageProvider.LOCAL,
        storage_key=f"imports/{workspace_id}/{uuid.uuid4().hex}.csv",
    )
    db.add(imp_file)
    db.flush()

    for idx, payload in enumerate(rows, start=1):
        db.add(
            ImportRecord(
                workspace_id=workspace_id,
                import_batch_id=batch.id,
                import_file_id=imp_file.id,
                row_number=idx,
                row_hash=uuid.uuid4().hex * 2,
                raw_payload=payload,
                normalized_payload=payload,
                status=ImportRecordStatus.VALID,
            )
        )
    db.commit()

    TransactionCommitService().commit_batch(
        db, workspace_id=workspace_id, batch_id=batch.id, actor=user
    )


def test_exact_matching_and_many_to_many_invoice_gr_links(session_factory) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "exact")

        # 1. Commit PO with 2 lines
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-3001",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "order_date": "2026-01-01",
                    "line_number": 1,
                    "item_reference": "SKU-1",
                    "description": "Item 1",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
                {
                    "po_number": "PO-3001",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "order_date": "2026-01-01",
                    "line_number": 2,
                    "item_reference": "SKU-2",
                    "description": "Item 2",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
            ],
        )

        # 2. Commit 2 GRs referencing PO-3001
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-3001-A",
                    "po_number_ref": "PO-3001",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "receipt_date": "2026-01-05",
                    "line_number": 1,
                    "po_line_number_ref": 1,
                    "received_quantity": "1",
                },
                {
                    "gr_number": "GR-3001-B",
                    "po_number_ref": "PO-3001",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "receipt_date": "2026-01-06",
                    "line_number": 1,
                    "po_line_number_ref": 2,
                    "received_quantity": "1",
                },
            ],
        )

        # 3. Commit 1 Invoice referencing PO-3001 and BOTH GRs
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-3001",
                    "po_number_ref": "PO-3001",
                    "gr_number_ref": "GR-3001-A, GR-3001-B",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "invoice_date": "2026-01-10",
                    "line_number": 1,
                    "po_line_number_ref": 1,
                    "description": "Line 1",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                }
            ],
        )

        # 4. Commit Payment referencing INV-3001
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PAYMENT,
            rows=[
                {
                    "payment_reference": "PAY-3001",
                    "invoice_number_ref": "INV-3001",
                    "vendor_code_raw": "V-EX",
                    "vendor_name_raw": "Exact Vendor",
                    "currency": "USD",
                    "amount": "200.00",
                    "payment_date": "2026-01-15",
                }
            ],
        )

        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws.id, PurchaseOrder.po_number == "PO-3001"
            )
        )
        gr_a = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-3001-A"
            )
        )
        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "INV-3001"
            )
        )
        pay = db.scalar(
            select(Payment).where(
                Payment.workspace_id == ws.id, Payment.payment_reference == "PAY-3001"
            )
        )
        assert po is not None and gr_a is not None and inv is not None and pay is not None
        assert gr_a.purchase_order_id == po.id
        assert gr_a.lines[0].purchase_order_line_id == po.lines[0].id
        assert inv.purchase_order_id == po.id
        assert inv.lines[0].purchase_order_line_id == po.lines[0].id
        assert pay.invoice_id == inv.id

        # N:M InvoiceGoodsReceiptLink rows + MATCHED state
        inv_gr_links = db.scalars(
            select(InvoiceGoodsReceiptLink).where(
                InvoiceGoodsReceiptLink.workspace_id == ws.id,
                InvoiceGoodsReceiptLink.invoice_id == inv.id,
            )
        ).all()
        assert len(inv_gr_links) == 2

        inv_gr_state = db.scalar(
            select(DocumentLinkState).where(
                DocumentLinkState.workspace_id == ws.id,
                DocumentLinkState.invoice_id == inv.id,
                DocumentLinkState.link_type == DocumentLinkType.INVOICE_TO_GR,
            )
        )
        assert inv_gr_state is not None
        assert inv_gr_state.status == DocumentLinkStatus.MATCHED
    finally:
        db.close()


def test_back_linking_and_history_preservation(session_factory) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "back")

        # Commit downstream documents FIRST (missing PO, GR, and Invoice)
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PAYMENT,
            rows=[
                {
                    "payment_reference": "PAY-BL-1",
                    "invoice_number_ref": "INV-BL-1",
                    "vendor_code_raw": "V-BL",
                    "vendor_name_raw": "Backlink Vendor",
                    "currency": "USD",
                    "amount": "100.00",
                    "payment_date": "2026-02-20",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-BL-1",
                    "po_number_ref": "PO-BL-1",
                    "gr_number_ref": "GR-BL-1",
                    "vendor_code_raw": "V-BL",
                    "vendor_name_raw": "Backlink Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-02-15",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-BL-1",
                    "po_number_ref": "PO-BL-1",
                    "vendor_code_raw": "V-BL",
                    "vendor_name_raw": "Backlink Vendor",
                    "receipt_date": "2026-02-10",
                }
            ],
        )

        # Verify Invoice -> GR was back-linked when GR-BL-1 arrived, and Payment -> Invoice was back-linked when INV-BL-1 arrived!
        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "INV-BL-1"
            )
        )
        pay = db.scalar(
            select(Payment).where(
                Payment.workspace_id == ws.id, Payment.payment_reference == "PAY-BL-1"
            )
        )
        assert inv is not None and pay is not None
        assert pay.invoice_id == inv.id
        assert inv.purchase_order_id is None  # PO-BL-1 not yet imported

        # Now commit PO-BL-1 -> triggers back-link for both GR-BL-1 and INV-BL-1
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-BL-1",
                    "vendor_code_raw": "V-BL",
                    "vendor_name_raw": "Backlink Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-02-01",
                }
            ],
        )

        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws.id, PurchaseOrder.po_number == "PO-BL-1"
            )
        )
        gr = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-BL-1"
            )
        )
        db.refresh(inv)
        assert po is not None and gr is not None
        assert gr.purchase_order_id == po.id
        assert inv.purchase_order_id == po.id

        # Check append-only history on Payment: UNMATCHED -> MATCHED via BACK_LINK
        pay_hist = db.scalars(
            select(DocumentLinkHistory)
            .where(
                DocumentLinkHistory.workspace_id == ws.id,
                DocumentLinkHistory.payment_id == pay.id,
            )
            .order_by(DocumentLinkHistory.created_at.asc())
        ).all()
        assert len(pay_hist) == 2
        assert pay_hist[0].previous_status is None
        assert pay_hist[0].new_status == DocumentLinkStatus.UNMATCHED
        assert pay_hist[0].matching_method == DocumentLinkMethod.EXACT_REF
        assert pay_hist[1].previous_status == DocumentLinkStatus.UNMATCHED
        assert pay_hist[1].new_status == DocumentLinkStatus.MATCHED
        assert pay_hist[1].matching_method == DocumentLinkMethod.BACK_LINK
    finally:
        db.close()


def test_ambiguity_vendor_mismatch_cross_workspace_and_idempotency(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user1, ws1 = _create_user_and_workspace(db, "amb1")
        user2, ws2 = _create_user_and_workspace(db, "amb2")

        # PO-WS2 in workspace 2 must never match GR in workspace 1
        _commit_rows(
            db,
            workspace_id=ws2.id,
            user=user2,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-CROSS",
                    "vendor_name_raw": "Shared Vendor",
                    "currency": "USD",
                    "total_amount": "50.00",
                    "order_date": "2026-03-01",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws1.id,
            user=user1,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-CROSS",
                    "po_number_ref": "PO-CROSS",
                    "vendor_name_raw": "Shared Vendor",
                    "receipt_date": "2026-03-02",
                }
            ],
        )
        gr_cross = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws1.id, GoodsReceipt.gr_number == "GR-CROSS"
            )
        )
        assert gr_cross is not None
        assert gr_cross.purchase_order_id is None

        # Vendor mismatch in same workspace -> AMBIGUOUS (never linked)
        _commit_rows(
            db,
            workspace_id=ws1.id,
            user=user1,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-V1",
                    "vendor_name_raw": "Vendor One",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-03-01",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws1.id,
            user=user1,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-V2",
                    "po_number_ref": "PO-V1",
                    "vendor_name_raw": "Vendor Two",
                    "receipt_date": "2026-03-05",
                }
            ],
        )
        gr_v2 = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws1.id, GoodsReceipt.gr_number == "GR-V2"
            )
        )
        assert gr_v2 is not None and gr_v2.purchase_order_id is None
        gr_v2_state = db.scalar(
            select(DocumentLinkState).where(
                DocumentLinkState.workspace_id == ws1.id,
                DocumentLinkState.goods_receipt_id == gr_v2.id,
            )
        )
        assert gr_v2_state is not None
        assert gr_v2_state.status == DocumentLinkStatus.AMBIGUOUS

        # Idempotent repeated linking creates zero duplicate history entries
        svc = DocumentLinkingService()
        res_repeat = svc.link_document(
            db,
            workspace_id=ws1.id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            document=gr_v2,
        )
        db.commit()
        assert res_repeat[0].history_recorded is False

        # Manual link state is never overwritten by automatic linking
        po_v1 = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws1.id, PurchaseOrder.po_number == "PO-V1"
            )
        )
        assert po_v1 is not None
        gr_v2_state.status = DocumentLinkStatus.MANUALLY_LINKED
        gr_v2.purchase_order_id = po_v1.id
        gr_v2_state.target_purchase_order_id = po_v1.id
        db.commit()

        res_manual = svc.link_document(
            db,
            workspace_id=ws1.id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            document=gr_v2,
        )
        assert res_manual[0].status == DocumentLinkStatus.MANUALLY_LINKED
        assert res_manual[0].history_recorded is False
    finally:
        db.close()


def test_concurrent_linking_and_commit_failure_isolation(
    session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "conc")
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-CONC-L",
                    "vendor_name_raw": "Conc Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-04-01",
                }
            ],
        )

        # Create GR in DB and link concurrently across 2 threads
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-CONC-L",
                    "po_number_ref": "PO-CONC-L",
                    "vendor_name_raw": "Conc Vendor",
                    "receipt_date": "2026-04-05",
                }
            ],
        )
        gr = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-CONC-L"
            )
        )
        assert gr is not None

        def _worker() -> str:
            s = session_factory()
            try:
                g = s.get(GoodsReceipt, gr.id)
                assert g is not None
                DocumentLinkingService().link_document(
                    s,
                    workspace_id=ws.id,
                    document_type=FinancialDocumentType.GOODS_RECEIPT,
                    document=g,
                )
                s.commit()
                return "ok"
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker)
            f2 = pool.submit(_worker)
            assert [f1.result(), f2.result()] == ["ok", "ok"]

        # Failure during linking does NOT roll back the committed financial document
        def _link_boom(*args, **kwargs):
            raise RuntimeError("Simulated linking failure")

        batch = ImportBatch(
            workspace_id=ws.id,
            uploaded_by_user_id=user.id,
            document_type=FinancialDocumentType.PAYMENT,
            status=ImportBatchStatus.VALIDATED,
            total_rows=1,
            valid_rows=1,
        )
        db.add(batch)
        db.flush()
        imp_file = ImportFile(
            workspace_id=ws.id,
            import_batch_id=batch.id,
            original_filename="pay.csv",
            content_type="text/csv",
            file_size_bytes=64,
            file_hash=uuid.uuid4().hex * 2,
            storage_provider=StorageProvider.LOCAL,
            storage_key=f"imports/{ws.id}/{uuid.uuid4().hex}.csv",
        )
        db.add(imp_file)
        db.flush()
        db.add(
            ImportRecord(
                workspace_id=ws.id,
                import_batch_id=batch.id,
                import_file_id=imp_file.id,
                row_number=1,
                row_hash=uuid.uuid4().hex * 2,
                raw_payload={"payment_reference": "PAY-LFAIL"},
                normalized_payload={
                    "payment_reference": "PAY-LFAIL",
                    "vendor_name_raw": "Conc Vendor",
                    "currency": "USD",
                    "amount": "10.00",
                    "payment_date": "2026-04-10",
                },
                status=ImportRecordStatus.VALID,
            )
        )
        db.commit()

        commit_svc = TransactionCommitService()
        monkeypatch.setattr(commit_svc.linking_service, "link_document", _link_boom)
        res = commit_svc.commit_batch(
            db, workspace_id=ws.id, batch_id=batch.id, actor=user
        )
        assert res.status == ImportBatchStatus.COMPLETED
        assert res.persisted_rows == 1
        pay = db.scalar(
            select(Payment).where(
                Payment.workspace_id == ws.id, Payment.payment_reference == "PAY-LFAIL"
            )
        )
        assert pay is not None
    finally:
        db.close()


def test_adversarial_explicit_po_line_ref_mismatch_does_not_fallback_to_item_ref(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "adv_lineref")
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-LREF-1",
                    "vendor_name_raw": "LineRef Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-06-01",
                    "line_number": 1,
                    "item_reference": "SKU-EXACT",
                    "description": "Line 1",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-LREF-1",
                    "po_number_ref": "PO-LREF-1",
                    "vendor_name_raw": "LineRef Vendor",
                    "receipt_date": "2026-06-05",
                    "line_number": 1,
                    "po_line_number_ref": 99,  # explicit non-existent PO line
                    "item_reference": "SKU-EXACT",
                    "received_quantity": "1",
                }
            ],
        )
        gr = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-LREF-1"
            )
        )
        assert gr is not None
        assert gr.purchase_order_id is not None
        assert gr.lines[0].purchase_order_line_id is None
    finally:
        db.close()


def test_adversarial_additive_lines_on_matched_document_link_po_lines(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "adv_addline")
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-ADD-1",
                    "vendor_name_raw": "AddLine Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "order_date": "2026-06-01",
                    "line_number": 1,
                    "description": "Line 1",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
                {
                    "po_number": "PO-ADD-1",
                    "vendor_name_raw": "AddLine Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "order_date": "2026-06-01",
                    "line_number": 2,
                    "description": "Line 2",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-ADD-1",
                    "po_number_ref": "PO-ADD-1",
                    "vendor_name_raw": "AddLine Vendor",
                    "receipt_date": "2026-06-05",
                    "line_number": 1,
                    "po_line_number_ref": 1,
                    "received_quantity": "1",
                }
            ],
        )
        # Second batch appends line 2 to existing matched GR-ADD-1
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-ADD-1",
                    "po_number_ref": "PO-ADD-1",
                    "vendor_name_raw": "AddLine Vendor",
                    "receipt_date": "2026-06-05",
                    "line_number": 2,
                    "po_line_number_ref": 2,
                    "received_quantity": "1",
                }
            ],
        )
        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws.id, PurchaseOrder.po_number == "PO-ADD-1"
            )
        )
        gr = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-ADD-1"
            )
        )
        assert po is not None and gr is not None
        po_lines = {line.line_number: line.id for line in po.lines}
        gr_lines = {line.line_number: line.purchase_order_line_id for line in gr.lines}
        assert gr_lines[1] == po_lines[1]
        assert gr_lines[2] == po_lines[2]
    finally:
        db.close()


def test_adversarial_partial_m2n_gr_refs_stays_unmatched_until_all_arrive(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "adv_part")
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-PART-1",
                    "vendor_name_raw": "Partial Vendor",
                    "receipt_date": "2026-06-01",
                }
            ],
        )
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-PART-1",
                    "gr_number_ref": "GR-PART-1, GR-PART-2",
                    "vendor_name_raw": "Partial Vendor",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-06-02",
                }
            ],
        )
        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "INV-PART-1"
            )
        )
        assert inv is not None
        state = db.scalar(
            select(DocumentLinkState).where(
                DocumentLinkState.workspace_id == ws.id,
                DocumentLinkState.invoice_id == inv.id,
                DocumentLinkState.link_type == DocumentLinkType.INVOICE_TO_GR,
            )
        )
        assert state is not None
        assert state.status == DocumentLinkStatus.UNMATCHED

        # Now commit GR-PART-2 -> back-links both GRs and transitions to MATCHED
        _commit_rows(
            db,
            workspace_id=ws.id,
            user=user,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-PART-2",
                    "vendor_name_raw": "Partial Vendor",
                    "receipt_date": "2026-06-03",
                }
            ],
        )
        db.refresh(state)
        assert state.status == DocumentLinkStatus.MATCHED
        links = db.scalars(
            select(InvoiceGoodsReceiptLink).where(
                InvoiceGoodsReceiptLink.workspace_id == ws.id,
                InvoiceGoodsReceiptLink.invoice_id == inv.id,
            )
        ).all()
        assert len(links) == 2
    finally:
        db.close()
