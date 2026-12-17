"""PostgreSQL integration tests for M03 WP-06.2 Vendor Resolution & Document Commit."""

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

from app.core.exceptions import ConflictException  # noqa: E402
from app.models import (  # noqa: E402
    ChangeSetStatus,
    DocumentChangeSet,
    DocumentChangeSetRecord,
    DocumentChangeType,
    FinancialDirection,
    FinancialDocumentRevision,
    FinancialDocumentType,
    GoodsReceipt,
    ImportBatch,
    ImportBatchStatus,
    ImportFile,
    ImportRecord,
    ImportRecordStatus,
    Invoice,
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
from app.services.transaction_commit_service import TransactionCommitService  # noqa: E402
from app.services.vendor_resolution_service import normalize_vendor_name  # noqa: E402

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
        username=f"wp062_{suffix}_{uid}",
        email=f"wp062_{suffix}_{uid}@example.com",
        password_hash="argon2id$test",
        full_name="WP06.2 Test User",
    )
    db.add(user)
    db.flush()

    ws = Workspace(
        name=f"WP06.2 WS {suffix} {uid}",
        slug=f"wp062-ws-{suffix}-{uid}",
        created_by_user_id=user.id,
    )
    db.add(ws)
    db.flush()
    return user, ws


def _create_validated_batch(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    document_type: FinancialDocumentType,
    rows: list[dict[str, Any]],
    statuses: list[ImportRecordStatus] | None = None,
) -> tuple[ImportBatch, list[ImportRecord]]:
    batch = ImportBatch(
        workspace_id=workspace_id,
        uploaded_by_user_id=user_id,
        document_type=document_type,
        status=ImportBatchStatus.VALIDATED,
        total_rows=len(rows),
        valid_rows=sum(
            1
            for idx in range(len(rows))
            if statuses is None or statuses[idx] == ImportRecordStatus.VALID
        ),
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

    records: list[ImportRecord] = []
    for idx, payload in enumerate(rows, start=1):
        rec = ImportRecord(
            workspace_id=workspace_id,
            import_batch_id=batch.id,
            import_file_id=imp_file.id,
            row_number=idx,
            row_hash=uuid.uuid4().hex * 2,
            raw_payload=payload,
            normalized_payload=payload,
            status=(
                statuses[idx - 1] if statuses is not None else ImportRecordStatus.VALID
            ),
        )
        records.append(rec)
    db.add_all(records)
    db.commit()
    return batch, records


def test_vendor_resolution_exact_alias_ambiguity_and_workspace_isolation(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws1 = _create_user_and_workspace(db, "vr1")
        _, ws2 = _create_user_and_workspace(db, "vr2")

        v1 = Vendor(
            workspace_id=ws1.id,
            vendor_code="V-100",
            canonical_name="Acme Supplies Ltd",
            normalized_name=normalize_vendor_name("Acme Supplies Ltd"),
        )
        v2 = Vendor(
            workspace_id=ws1.id,
            vendor_code="V-200",
            canonical_name="Beta Logistics",
            normalized_name=normalize_vendor_name("Beta Logistics"),
        )
        db.add_all([v1, v2])
        db.flush()

        alias = VendorAlias(
            workspace_id=ws1.id,
            vendor_id=v1.id,
            alias_name="Acme Supplies",
            normalized_alias=normalize_vendor_name("Acme Supplies"),
            created_by_user_id=user.id,
        )
        db.add(alias)
        db.commit()

        # Batch 1: alias match + conflicting code/name + similar-but-distinct name (no fuzzy merge)
        batch, records = _create_validated_batch(
            db,
            workspace_id=ws1.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-ALIAS-1",
                    "vendor_name_raw": "Acme Supplies",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "order_date": "2026-01-01",
                },
                {
                    "po_number": "PO-CONFLICT-1",
                    "vendor_code_raw": "V-100",
                    "vendor_name_raw": "Beta Logistics",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "order_date": "2026-01-02",
                },
                {
                    "po_number": "PO-NOFUZZY-1",
                    "vendor_name_raw": "Acme Supplies Limited",
                    "currency": "USD",
                    "total_amount": "300.00",
                    "order_date": "2026-01-03",
                },
            ],
        )

        svc = TransactionCommitService()
        res = svc.commit_batch(
            db, workspace_id=ws1.id, batch_id=batch.id, actor=user
        )

        assert res.status == ImportBatchStatus.COMPLETED_WITH_ERRORS
        assert res.documents_created == 2
        assert res.persisted_rows == 2
        assert res.conflict_rows == 1
        assert res.vendor_cases_created == 1

        # Conflicting PO must NOT be created
        conflict_po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws1.id,
                PurchaseOrder.po_number == "PO-CONFLICT-1",
            )
        )
        assert conflict_po is None

        # Similar name created a distinct Vendor (never fuzzy merged)
        distinct_po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws1.id,
                PurchaseOrder.po_number == "PO-NOFUZZY-1",
            )
        )
        assert distinct_po is not None
        assert distinct_po.vendor_id != v1.id

        # VendorResolutionCase holds the conflicting record
        vcase = db.scalar(
            select(VendorResolutionCase).where(
                VendorResolutionCase.workspace_id == ws1.id,
                VendorResolutionCase.import_batch_id == batch.id,
            )
        )
        assert vcase is not None
        assert vcase.status == VendorResolutionStatus.PENDING
        assert set(vcase.candidate_vendor_ids_json or []) == {str(v1.id), str(v2.id)}

        link = db.scalar(
            select(VendorResolutionCaseRecord).where(
                VendorResolutionCaseRecord.workspace_id == ws1.id,
                VendorResolutionCaseRecord.resolution_case_id == vcase.id,
            )
        )
        assert link is not None
        assert link.import_record_id == records[1].id

        # Workspace 2 remains completely isolated
        ws2_vendors = db.scalars(
            select(Vendor).where(Vendor.workspace_id == ws2.id)
        ).all()
        assert ws2_vendors == []
    finally:
        db.close()


def test_commit_grouping_header_only_lines_provenance_and_missing_refs(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "grp")
        svc = TransactionCommitService()

        # 1. PO with 2 line rows -> 1 PurchaseOrder + 2 PurchaseOrderLine + 2 FinancialDocumentRevision
        po_batch, po_recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-1001",
                    "vendor_code_raw": "V-GRP",
                    "vendor_name_raw": "Gamma Corp",
                    "currency": "USD",
                    "total_amount": "150.00",
                    "order_date": "2026-02-01",
                    "line_number": 1,
                    "item_reference": "ITEM-A",
                    "description": "Item A description",
                    "quantity": "1",
                    "unit_price": "50.00",
                    "line_total": "50.00",
                },
                {
                    "po_number": "PO-1001",
                    "vendor_code_raw": "V-GRP",
                    "vendor_name_raw": "Gamma Corp",
                    "currency": "USD",
                    "total_amount": "150.00",
                    "order_date": "2026-02-01",
                    "line_number": 2,
                    "item_reference": "ITEM-B",
                    "description": "Item B description",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
            ],
        )
        po_res = svc.commit_batch(db, workspace_id=ws.id, batch_id=po_batch.id, actor=user)
        assert po_res.status == ImportBatchStatus.COMPLETED
        assert po_res.documents_created == 1
        assert po_res.lines_added == 2
        assert po_res.persisted_rows == 2

        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.workspace_id == ws.id, PurchaseOrder.po_number == "PO-1001"
            )
        )
        assert po is not None
        assert len(po.lines) == 2

        revs = db.scalars(
            select(FinancialDocumentRevision).where(
                FinancialDocumentRevision.workspace_id == ws.id,
                FinancialDocumentRevision.document_id == po.id,
            )
        ).all()
        assert len(revs) == 2
        assert {r.import_record_id for r in revs} == {po_recs[0].id, po_recs[1].id}
        assert {r.change_type for r in revs} == {
            DocumentChangeType.CREATED,
            DocumentChangeType.LINE_ADDED,
        }

        # 2. Header-only GoodsReceipt referencing missing PO -> still committed!
        gr_batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.GOODS_RECEIPT,
            rows=[
                {
                    "gr_number": "GR-9001",
                    "po_number_ref": "PO-MISSING",
                    "vendor_code_raw": "V-GRP",
                    "vendor_name_raw": "Gamma Corp",
                    "receipt_date": "2026-02-05",
                }
            ],
        )
        gr_res = svc.commit_batch(db, workspace_id=ws.id, batch_id=gr_batch.id, actor=user)
        assert gr_res.status == ImportBatchStatus.COMPLETED
        assert gr_res.documents_created == 1
        assert gr_res.lines_added == 0

        gr = db.scalar(
            select(GoodsReceipt).where(
                GoodsReceipt.workspace_id == ws.id, GoodsReceipt.gr_number == "GR-9001"
            )
        )
        assert gr is not None
        assert gr.purchase_order_id is None
        assert gr.po_number_ref == "PO-MISSING"

        # 3. Credit Note Invoice & Payment referencing missing upstream docs
        inv_batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "CN-500",
                    "document_subtype": "credit_note",
                    "po_number_ref": "PO-MISSING",
                    "gr_number_ref": "GR-MISSING",
                    "vendor_code_raw": "V-GRP",
                    "vendor_name_raw": "Gamma Corp",
                    "currency": "USD",
                    "total_amount": "25.00",
                    "invoice_date": "2026-02-10",
                }
            ],
        )
        inv_res = svc.commit_batch(db, workspace_id=ws.id, batch_id=inv_batch.id, actor=user)
        assert inv_res.status == ImportBatchStatus.COMPLETED
        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "CN-500"
            )
        )
        assert inv is not None
        assert inv.document_subtype == InvoiceSubtype.CREDIT_NOTE
        assert inv.financial_direction == FinancialDirection.CREDIT

        pay_batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PAYMENT,
            rows=[
                {
                    "payment_reference": "PAY-700",
                    "invoice_number_ref": "INV-MISSING",
                    "vendor_code_raw": "V-GRP",
                    "vendor_name_raw": "Gamma Corp",
                    "currency": "USD",
                    "amount": "125.00",
                    "payment_date": "2026-02-15",
                }
            ],
        )
        pay_res = svc.commit_batch(db, workspace_id=ws.id, batch_id=pay_batch.id, actor=user)
        assert pay_res.status == ImportBatchStatus.COMPLETED
        pay = db.scalar(
            select(Payment).where(
                Payment.workspace_id == ws.id, Payment.payment_reference == "PAY-700"
            )
        )
        assert pay is not None
        assert pay.invoice_id is None
    finally:
        db.close()


def test_duplicate_skip_additive_lines_and_change_set_lifecycle(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "chg")
        svc = TransactionCommitService()

        # Initial Invoice with line 1
        b1, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-03-01",
                    "line_number": 1,
                    "description": "Consulting",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                }
            ],
        )
        svc.commit_batch(db, workspace_id=ws.id, batch_id=b1.id, actor=user)

        # Exact duplicate -> DUPLICATE_SKIPPED
        b2, b2_recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-03-01",
                    "line_number": 1,
                    "description": "Consulting",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                }
            ],
        )
        res2 = svc.commit_batch(db, workspace_id=ws.id, batch_id=b2.id, actor=user)
        assert res2.skipped_rows == 1
        assert res2.persisted_rows == 0
        db.refresh(b2_recs[0])
        assert b2_recs[0].status == ImportRecordStatus.DUPLICATE_SKIPPED

        # Additive line 2 -> LINE_ADDED, revision_number == 2
        b3, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "100.00",
                    "invoice_date": "2026-03-01",
                    "line_number": 2,
                    "description": "Expenses",
                    "quantity": "1",
                    "unit_price": "0.00",
                    "line_total": "0.00",
                }
            ],
        )
        res3 = svc.commit_batch(db, workspace_id=ws.id, batch_id=b3.id, actor=user)
        assert res3.lines_added == 1
        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "INV-200"
            )
        )
        assert inv is not None
        assert inv.revision_number == 2
        assert len(inv.lines) == 2

        # Changed header amount -> DocumentChangeSet (PENDING), original document untouched
        b4, b4_recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "250.00",
                    "invoice_date": "2026-03-01",
                    "line_number": 1,
                    "description": "Consulting",
                    "quantity": "1",
                    "unit_price": "250.00",
                    "line_total": "250.00",
                }
            ],
        )
        res4 = svc.commit_batch(db, workspace_id=ws.id, batch_id=b4.id, actor=user)
        assert res4.status == ImportBatchStatus.COMPLETED_WITH_ERRORS
        assert res4.change_sets_created == 1
        assert res4.conflict_rows == 1

        db.refresh(inv)
        assert str(inv.total_amount) == "100.0000"

        cs = db.scalar(
            select(DocumentChangeSet).where(
                DocumentChangeSet.workspace_id == ws.id,
                DocumentChangeSet.invoice_id == inv.id,
                DocumentChangeSet.status == ChangeSetStatus.PENDING,
            )
        )
        assert cs is not None
        assert cs.base_revision_number == 2
        assert "total_amount" in cs.diff_summary_json["header_changes"]

        cs_rec = db.scalar(
            select(DocumentChangeSetRecord).where(
                DocumentChangeSetRecord.workspace_id == ws.id,
                DocumentChangeSetRecord.change_set_id == cs.id,
            )
        )
        assert cs_rec is not None
        assert cs_rec.import_record_id == b4_recs[0].id

        # Second conflicting batch while PENDING exists -> no duplicate pending change set
        b5, b5_recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "300.00",
                    "invoice_date": "2026-03-01",
                }
            ],
        )
        res5 = svc.commit_batch(db, workspace_id=ws.id, batch_id=b5.id, actor=user)
        assert res5.change_sets_created == 0
        assert res5.conflict_rows == 1
        db.refresh(b5_recs[0])
        assert b5_recs[0].status == ImportRecordStatus.CONFLICT_PENDING

        # Mark cs REJECTED and re-submit identical proposal -> respected as DUPLICATE_SKIPPED
        cs.status = ChangeSetStatus.REJECTED
        db.commit()

        b6, b6_recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-200",
                    "vendor_name_raw": "Delta Services",
                    "currency": "USD",
                    "total_amount": "250.00",
                    "invoice_date": "2026-03-01",
                    "line_number": 1,
                    "description": "Consulting",
                    "quantity": "1",
                    "unit_price": "250.00",
                    "line_total": "250.00",
                }
            ],
        )
        res6 = svc.commit_batch(db, workspace_id=ws.id, batch_id=b6.id, actor=user)
        assert res6.change_sets_created == 0
        assert res6.skipped_rows == 1
        db.refresh(b6_recs[0])
        assert b6_recs[0].status == ImportRecordStatus.DUPLICATE_SKIPPED
    finally:
        db.close()


def test_partial_failure_retry_idempotency_and_concurrent_commit(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "retry")

        # 1. Partial failure: 2 valid POs, 2nd PO has invalid currency causing DB CheckConstraint failure
        batch, recs = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            rows=[
                {
                    "po_number": "PO-OK-1",
                    "vendor_name_raw": "Epsilon Inc",
                    "currency": "USD",
                    "total_amount": "50.00",
                    "order_date": "2026-04-01",
                },
                {
                    "po_number": "PO-BAD-2",
                    "vendor_name_raw": "Epsilon Inc",
                    "currency": "US",  # violates 3-char currency check constraint
                    "total_amount": "75.00",
                    "order_date": "2026-04-02",
                },
            ],
        )

        svc = TransactionCommitService()
        res_partial = svc.commit_batch(
            db, workspace_id=ws.id, batch_id=batch.id, actor=user
        )
        assert res_partial.status == ImportBatchStatus.COMPLETED_WITH_ERRORS
        assert res_partial.documents_created == 1
        assert res_partial.persisted_rows == 1
        assert len(res_partial.group_errors) == 1

        # Fix the failed row's payload, mark batch FAILED (simulating retryable failed commit), and retry
        db.refresh(recs[1])
        recs[1].normalized_payload = {
            **recs[1].normalized_payload,
            "currency": "USD",
        }
        batch_obj = db.get(ImportBatch, batch.id)
        assert batch_obj is not None
        batch_obj.status = ImportBatchStatus.FAILED
        db.commit()

        res_retry = svc.commit_batch(
            db, workspace_id=ws.id, batch_id=batch.id, actor=user
        )
        assert res_retry.status == ImportBatchStatus.COMPLETED
        assert res_retry.documents_created == 1
        assert res_retry.persisted_rows == 2

        # 2. Concurrent commit attempts on a fresh VALIDATED batch
        conc_batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PAYMENT,
            rows=[
                {
                    "payment_reference": "PAY-CONC-1",
                    "vendor_name_raw": "Epsilon Inc",
                    "currency": "USD",
                    "amount": "90.00",
                    "payment_date": "2026-04-10",
                }
            ],
        )

        def _worker() -> str:
            s = session_factory()
            try:
                actor = s.get(User, user.id)
                assert actor is not None
                TransactionCommitService().commit_batch(
                    s, workspace_id=ws.id, batch_id=conc_batch.id, actor=actor
                )
                return "committed"
            except ConflictException as exc:
                assert exc.code == "INVALID_BATCH_STATUS"
                return "conflict"
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker)
            f2 = pool.submit(_worker)
            outcomes = sorted([f1.result(), f2.result()])

        assert outcomes == ["committed", "conflict"]
    finally:
        db.close()


def test_adversarial_invoice_alias_lines_grouped_by_resolved_vendor(
    session_factory,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "adv_inv")
        vendor = Vendor(
            workspace_id=ws.id,
            vendor_code="V-ADV",
            canonical_name="Adversarial Vendor",
            normalized_name=normalize_vendor_name("Adversarial Vendor"),
        )
        db.add(vendor)
        db.flush()

        db.add(
            VendorAlias(
                workspace_id=ws.id,
                vendor_id=vendor.id,
                alias_name="Adv Alias",
                normalized_alias=normalize_vendor_name("Adv Alias"),
                created_by_user_id=user.id,
            )
        )
        db.commit()

        batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.INVOICE,
            rows=[
                {
                    "invoice_number": "INV-ADV-1",
                    "vendor_code_raw": "V-ADV",
                    "vendor_name_raw": "Adversarial Vendor",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "invoice_date": "2026-05-01",
                    "line_number": 1,
                    "description": "Line 1",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
                {
                    "invoice_number": "INV-ADV-1",
                    "vendor_name_raw": "Adv Alias",
                    "currency": "USD",
                    "total_amount": "200.00",
                    "invoice_date": "2026-05-01",
                    "line_number": 2,
                    "description": "Line 2",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                },
            ],
        )

        res = TransactionCommitService().commit_batch(
            db, workspace_id=ws.id, batch_id=batch.id, actor=user
        )
        assert res.status == ImportBatchStatus.COMPLETED
        assert res.documents_created == 1
        assert res.lines_added == 2
        assert res.change_sets_created == 0
        assert res.persisted_rows == 2

        inv = db.scalar(
            select(Invoice).where(
                Invoice.workspace_id == ws.id, Invoice.invoice_number == "INV-ADV-1"
            )
        )
        assert inv is not None
        assert inv.vendor_id == vendor.id
        assert len(inv.lines) == 2
    finally:
        db.close()


def test_adversarial_outer_failure_transitions_importing_batch_to_failed(
    session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = session_factory()
    try:
        user, ws = _create_user_and_workspace(db, "adv_fail")
        batch, _ = _create_validated_batch(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            document_type=FinancialDocumentType.PAYMENT,
            rows=[
                {
                    "payment_reference": "PAY-ADV-1",
                    "vendor_name_raw": "Adv Pay Vendor",
                    "currency": "USD",
                    "amount": "50.00",
                    "payment_date": "2026-05-02",
                }
            ],
        )

        svc = TransactionCommitService()

        def _boom(*args, **kwargs):
            raise RuntimeError("Simulated infrastructure failure")

        monkeypatch.setattr(svc.commit_repo, "list_eligible_valid_records", _boom)

        with pytest.raises(RuntimeError, match="Simulated infrastructure failure"):
            svc.commit_batch(db, workspace_id=ws.id, batch_id=batch.id, actor=user)

        refreshed = db.get(ImportBatch, batch.id)
        assert refreshed is not None
        assert refreshed.status == ImportBatchStatus.FAILED
        assert "Simulated infrastructure failure" in (refreshed.error_summary or "")

        # Verify retry succeeds once infrastructure recovers
        monkeypatch.undo()
        res_retry = svc.commit_batch(
            db, workspace_id=ws.id, batch_id=batch.id, actor=user
        )
        assert res_retry.status == ImportBatchStatus.COMPLETED
        assert res_retry.persisted_rows == 1
    finally:
        db.close()
