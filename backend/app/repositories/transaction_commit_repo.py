"""Workspace-scoped repository for TransactionCommitService (WP-06.2)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.financial import (
    GoodsReceipt,
    Invoice,
    Payment,
    PurchaseOrder,
)
from app.models.financial_enums import (
    ChangeSetStatus,
    FinancialDocumentType,
    ImportBatchStatus,
    ImportRecordStatus,
    InvoiceSubtype,
)
from app.models.imports import ImportBatch, ImportRecord
from app.models.transaction_linking import DocumentChangeSet, DocumentChangeSetRecord


class TransactionCommitRepository:
    """Encapsulates atomic batch claims, locking lookups, and change-set queries."""

    def claim_batch_for_commit(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        started_at: datetime,
    ) -> bool:
        """Atomically transition an eligible VALIDATED or commit-failed batch to IMPORTING."""
        stmt = (
            update(ImportBatch)
            .where(
                ImportBatch.id == batch_id,
                ImportBatch.workspace_id == workspace_id,
                (
                    (ImportBatch.status == ImportBatchStatus.VALIDATED)
                    | (
                        (ImportBatch.status == ImportBatchStatus.FAILED)
                        & (ImportBatch.valid_rows > 0)
                    )
                ),
            )
            .values(
                status=ImportBatchStatus.IMPORTING,
                started_at=started_at,
                completed_at=None,
                error_summary=None,
            )
            .returning(ImportBatch.id)
        )
        return db.scalar(stmt) is not None

    def list_eligible_valid_records(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> list[ImportRecord]:
        """Load VALID ImportRecords in deterministic file + row order."""
        stmt = (
            select(ImportRecord)
            .where(
                ImportRecord.workspace_id == workspace_id,
                ImportRecord.import_batch_id == batch_id,
                ImportRecord.status == ImportRecordStatus.VALID,
            )
            .order_by(ImportRecord.import_file_id.asc(), ImportRecord.row_number.asc())
        )
        return list(db.scalars(stmt).all())

    def get_purchase_order_for_update(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        po_number: str,
    ) -> PurchaseOrder | None:
        stmt = (
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.lines))
            .where(
                PurchaseOrder.workspace_id == workspace_id,
                PurchaseOrder.po_number == po_number,
            )
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_goods_receipt_for_update(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        gr_number: str,
    ) -> GoodsReceipt | None:
        stmt = (
            select(GoodsReceipt)
            .options(selectinload(GoodsReceipt.lines))
            .where(
                GoodsReceipt.workspace_id == workspace_id,
                GoodsReceipt.gr_number == gr_number,
            )
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_invoice_for_update(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_id: uuid.UUID,
        invoice_number: str,
        document_subtype: InvoiceSubtype,
    ) -> Invoice | None:
        stmt = (
            select(Invoice)
            .options(selectinload(Invoice.lines))
            .where(
                Invoice.workspace_id == workspace_id,
                Invoice.vendor_id == vendor_id,
                Invoice.invoice_number == invoice_number,
                Invoice.document_subtype == document_subtype,
            )
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_payment_for_update(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        payment_reference: str,
    ) -> Payment | None:
        stmt = (
            select(Payment)
            .where(
                Payment.workspace_id == workspace_id,
                Payment.payment_reference == payment_reference,
            )
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_pending_change_set(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document_id: uuid.UUID,
    ) -> DocumentChangeSet | None:
        stmt = select(DocumentChangeSet).where(
            DocumentChangeSet.workspace_id == workspace_id,
            DocumentChangeSet.document_type == document_type,
            DocumentChangeSet.status == ChangeSetStatus.PENDING,
        )
        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            stmt = stmt.where(DocumentChangeSet.purchase_order_id == document_id)
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            stmt = stmt.where(DocumentChangeSet.goods_receipt_id == document_id)
        elif document_type == FinancialDocumentType.INVOICE:
            stmt = stmt.where(DocumentChangeSet.invoice_id == document_id)
        else:
            stmt = stmt.where(DocumentChangeSet.payment_id == document_id)
        return db.scalar(stmt)

    def list_rejected_change_sets(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document_id: uuid.UUID,
    ) -> list[DocumentChangeSet]:
        stmt = select(DocumentChangeSet).where(
            DocumentChangeSet.workspace_id == workspace_id,
            DocumentChangeSet.document_type == document_type,
            DocumentChangeSet.status == ChangeSetStatus.REJECTED,
        )
        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            stmt = stmt.where(DocumentChangeSet.purchase_order_id == document_id)
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            stmt = stmt.where(DocumentChangeSet.goods_receipt_id == document_id)
        elif document_type == FinancialDocumentType.INVOICE:
            stmt = stmt.where(DocumentChangeSet.invoice_id == document_id)
        else:
            stmt = stmt.where(DocumentChangeSet.payment_id == document_id)
        return list(db.scalars(stmt).all())

    def link_record_to_change_set_if_absent(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        change_set_id: uuid.UUID,
        record: ImportRecord,
    ) -> None:
        existing = db.scalar(
            select(DocumentChangeSetRecord).where(
                DocumentChangeSetRecord.workspace_id == workspace_id,
                DocumentChangeSetRecord.import_record_id == record.id,
            )
        )
        if existing is None:
            db.add(
                DocumentChangeSetRecord(
                    workspace_id=workspace_id,
                    change_set_id=change_set_id,
                    import_record_id=record.id,
                )
            )

    def recompute_batch_counts(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> dict[str, int]:
        rows = db.execute(
            select(ImportRecord.status, func.count(ImportRecord.id))
            .where(
                ImportRecord.workspace_id == workspace_id,
                ImportRecord.import_batch_id == batch_id,
            )
            .group_by(ImportRecord.status)
        ).all()
        counts = {status.value: count for status, count in rows}
        total = sum(counts.values())
        return {
            "total_rows": total,
            "valid_rows": counts.get(ImportRecordStatus.VALID.value, 0)
            + counts.get(ImportRecordStatus.PERSISTED.value, 0),
            "invalid_rows": counts.get(ImportRecordStatus.INVALID.value, 0),
            "persisted_rows": counts.get(ImportRecordStatus.PERSISTED.value, 0),
            "skipped_rows": counts.get(ImportRecordStatus.DUPLICATE_SKIPPED.value, 0)
            + counts.get(ImportRecordStatus.SUPERSEDED.value, 0),
            "conflict_rows": counts.get(ImportRecordStatus.CONFLICT_PENDING.value, 0),
        }
