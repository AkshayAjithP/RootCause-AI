"""Workspace-scoped duplicate and conflict detection for WP-05 validation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.financial import GoodsReceipt, Invoice, Payment, PurchaseOrder
from app.models.financial_enums import (
    FinancialDocumentType,
    ImportRecordStatus,
    ValidationSeverity,
)
from app.models.imports import ImportRecord
from app.services.validation.models import ValidationIssueDraft
from app.services.validation.rules import extract_business_key


@dataclass(frozen=True)
class DuplicateConflictOutcome:
    """Result of checking a normalized row against persisted and in-batch records."""

    override_status: ImportRecordStatus | None = None
    conflict_reason: str | None = None
    issue: ValidationIssueDraft | None = None


class WorkspaceDuplicateConflictDetector:
    """Checks workspace-scoped row_hash + provenance and financial business keys."""

    def __init__(self) -> None:
        self._seen_in_batch: set[tuple[str, tuple[str, ...] | None]] = set()

    def check_chunk(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        rows: list[tuple[str, dict[str, Any]]],
    ) -> list[DuplicateConflictOutcome]:
        """Evaluate a chunk of (row_hash, normalized_payload) within workspace_id."""
        if not rows:
            return []

        row_hashes = {rh for rh, _ in rows}
        persisted_by_hash: dict[str, list[ImportRecord]] = {}
        stmt = select(ImportRecord).where(
            ImportRecord.workspace_id == workspace_id,
            ImportRecord.status == ImportRecordStatus.PERSISTED,
            ImportRecord.row_hash.in_(row_hashes),
        )
        for rec in db.scalars(stmt).all():
            persisted_by_hash.setdefault(rec.row_hash, []).append(rec)

        existing_doc_keys = self._load_existing_business_keys(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            rows=rows,
        )

        outcomes: list[DuplicateConflictOutcome] = []
        for row_hash, payload in rows:
            bkey = extract_business_key(document_type, payload)
            in_batch_sig = (row_hash, bkey)

            # 1. Exact duplicate already seen earlier in the same batch
            if bkey is not None and in_batch_sig in self._seen_in_batch:
                outcomes.append(
                    DuplicateConflictOutcome(
                        override_status=ImportRecordStatus.DUPLICATE_SKIPPED,
                        issue=ValidationIssueDraft(
                            severity=ValidationSeverity.WARNING,
                            issue_code="DUPLICATE_ROW_IN_BATCH",
                            field_name=None,
                            message="Exact duplicate row already encountered earlier in this import batch.",
                            raw_value=bkey[-1],
                        ),
                    )
                )
                continue

            # 2. Exact duplicate against a previously persisted ImportRecord (verified by BOTH row_hash and business key)
            matching_persisted = persisted_by_hash.get(row_hash, [])
            exact_provenance_match = False
            for prev_rec in matching_persisted:
                prev_bkey = extract_business_key(document_type, prev_rec.normalized_payload or {})
                if bkey is not None and prev_bkey == bkey:
                    exact_provenance_match = True
                    break

            if exact_provenance_match and bkey is not None:
                self._seen_in_batch.add(in_batch_sig)
                outcomes.append(
                    DuplicateConflictOutcome(
                        override_status=ImportRecordStatus.DUPLICATE_SKIPPED,
                        issue=ValidationIssueDraft(
                            severity=ValidationSeverity.WARNING,
                            issue_code="DUPLICATE_ROW_SKIPPED",
                            field_name=None,
                            message=(
                                f"Identical record for document '{bkey[-1]}' was previously persisted "
                                "in this workspace and will be skipped."
                            ),
                            raw_value=bkey[-1],
                        ),
                    )
                )
                continue

            # 3. Same business key already exists in committed financial tables with changed content -> conflict_pending
            if bkey is not None and bkey in existing_doc_keys:
                reason = (
                    f"Document '{bkey[-1]}' already exists in this workspace with different content; "
                    "explicit review confirmation is required before updating."
                )
                self._seen_in_batch.add(in_batch_sig)
                outcomes.append(
                    DuplicateConflictOutcome(
                        override_status=ImportRecordStatus.CONFLICT_PENDING,
                        conflict_reason=reason,
                        issue=ValidationIssueDraft(
                            severity=ValidationSeverity.WARNING,
                            issue_code="EXISTING_DOCUMENT_CONFLICT",
                            field_name=None,
                            message=reason,
                            raw_value=bkey[-1],
                        ),
                    )
                )
                continue

            if bkey is not None:
                self._seen_in_batch.add(in_batch_sig)
            outcomes.append(DuplicateConflictOutcome())

        return outcomes

    def _load_existing_business_keys(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        rows: list[tuple[str, dict[str, Any]]],
    ) -> set[tuple[str, ...]]:
        found: set[tuple[str, ...]] = set()
        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            po_nums = {str(p["po_number"]) for _, p in rows if p.get("po_number")}
            if po_nums:
                stmt = select(PurchaseOrder.po_number).where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.po_number.in_(po_nums),
                )
                for num in db.scalars(stmt).all():
                    found.add(("po", num))
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            gr_nums = {str(p["gr_number"]) for _, p in rows if p.get("gr_number")}
            if gr_nums:
                stmt = select(GoodsReceipt.gr_number).where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.gr_number.in_(gr_nums),
                )
                for num in db.scalars(stmt).all():
                    found.add(("gr", num))
        elif document_type == FinancialDocumentType.INVOICE:
            inv_nums = {str(p["invoice_number"]) for _, p in rows if p.get("invoice_number")}
            if inv_nums:
                stmt = select(
                    Invoice.invoice_number,
                    Invoice.document_subtype,
                    Invoice.vendor_code_raw,
                    Invoice.vendor_name_raw,
                ).where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.invoice_number.in_(inv_nums),
                )
                for inv_num, subtype, vcode, vname in db.execute(stmt).all():
                    subtype_val = subtype.value if hasattr(subtype, "value") else str(subtype)
                    if vcode:
                        found.add(("invoice", str(vcode).lower(), inv_num, subtype_val))
                    if vname:
                        found.add(("invoice", str(vname).lower(), inv_num, subtype_val))
        elif document_type == FinancialDocumentType.PAYMENT:
            pay_refs = {str(p["payment_reference"]) for _, p in rows if p.get("payment_reference")}
            if pay_refs:
                stmt = select(Payment.payment_reference).where(
                    Payment.workspace_id == workspace_id,
                    Payment.payment_reference.in_(pay_refs),
                )
                for ref in db.scalars(stmt).all():
                    found.add(("payment", ref))
        return found
