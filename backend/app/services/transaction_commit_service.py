"""Deterministic financial document commit engine (WP-06.2)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException, NotFoundException
from app.models.financial import (
    FinancialDocumentRevision,
    GoodsReceipt,
    GoodsReceiptLine,
    Invoice,
    InvoiceLine,
    Payment,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.models.financial_enums import (
    ChangeSetStatus,
    DocumentChangeType,
    FinancialDirection,
    FinancialDocumentType,
    ImportBatchStatus,
    ImportRecordStatus,
    InvoiceSubtype,
)
from app.models.imports import ImportRecord
from app.models.transaction_linking import DocumentChangeSet
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.import_repo import ImportRepository
from app.repositories.transaction_commit_repo import TransactionCommitRepository
from app.services.document_linking_service import DocumentLinkingService
from app.services.vendor_resolution_service import (
    VendorResolutionService,
    normalize_vendor_name,
)


@dataclass(frozen=True)
class CommitBatchResult:
    """Summary returned after committing eligible records of an ImportBatch."""

    batch_id: uuid.UUID
    status: ImportBatchStatus
    total_rows: int
    persisted_rows: int
    skipped_rows: int
    conflict_rows: int
    invalid_rows: int
    documents_created: int
    lines_added: int
    change_sets_created: int
    vendor_cases_created: int
    group_errors: list[str]


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    return Decimal(str(val))


def _to_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    return date.fromisoformat(str(val))


def _to_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    return int(val)


def _norm_dec_str(val: Any) -> str | None:
    if val is None or val == "":
        return None
    return str(Decimal(str(val)).normalize())


def _norm_date_str(val: Any) -> str | None:
    d = _to_date(val)
    return d.isoformat() if d is not None else None


def _norm_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s or None


def _group_key_for_record(
    document_type: FinancialDocumentType,
    payload: dict[str, Any],
) -> tuple[str, ...]:
    if document_type == FinancialDocumentType.PURCHASE_ORDER:
        return ("po", str(payload["po_number"]).strip())
    if document_type == FinancialDocumentType.GOODS_RECEIPT:
        return ("gr", str(payload["gr_number"]).strip())
    if document_type == FinancialDocumentType.INVOICE:
        vendor_hint = _norm_str(payload.get("vendor_code_raw")) or normalize_vendor_name(
            _norm_str(payload.get("vendor_name_raw"))
        )
        subtype = _norm_str(payload.get("document_subtype")) or InvoiceSubtype.STANDARD_INVOICE.value
        return (
            "invoice",
            vendor_hint.casefold(),
            str(payload["invoice_number"]).strip(),
            subtype,
        )
    if document_type == FinancialDocumentType.PAYMENT:
        return ("payment", str(payload["payment_reference"]).strip())
    raise ValueError(f"Unsupported document_type: {document_type}")


def _extract_proposed_snapshot(
    document_type: FinancialDocumentType,
    records: list[ImportRecord],
) -> dict[str, Any]:
    first = records[0].normalized_payload or {}
    lines_by_num: dict[int, dict[str, Any]] = {}

    if document_type == FinancialDocumentType.PURCHASE_ORDER:
        header = {
            "po_number": _norm_str(first.get("po_number")),
            "vendor_code_raw": _norm_str(first.get("vendor_code_raw")),
            "vendor_name_raw": _norm_str(first.get("vendor_name_raw")),
            "currency": (_norm_str(first.get("currency")) or "").upper(),
            "total_amount": _norm_dec_str(first.get("total_amount")),
            "tax_amount": _norm_dec_str(first.get("tax_amount")),
            "order_date": _norm_date_str(first.get("order_date")),
            "expected_delivery_date": _norm_date_str(first.get("expected_delivery_date")),
            "status": _norm_str(first.get("status")) or "open",
        }
        for rec in records:
            p = rec.normalized_payload or {}
            ln = _to_int(p.get("line_number"))
            if ln is not None:
                lines_by_num[ln] = {
                    "line_number": ln,
                    "item_reference": _norm_str(p.get("item_reference")),
                    "description": _norm_str(p.get("description")),
                    "quantity": _norm_dec_str(p.get("quantity")),
                    "unit_of_measure": _norm_str(p.get("unit_of_measure")),
                    "unit_price": _norm_dec_str(p.get("unit_price")),
                    "tax_amount": _norm_dec_str(p.get("line_tax_amount")),
                    "line_total": _norm_dec_str(p.get("line_total")),
                }
    elif document_type == FinancialDocumentType.GOODS_RECEIPT:
        header = {
            "gr_number": _norm_str(first.get("gr_number")),
            "po_number_ref": _norm_str(first.get("po_number_ref")),
            "vendor_code_raw": _norm_str(first.get("vendor_code_raw")),
            "vendor_name_raw": _norm_str(first.get("vendor_name_raw")),
            "receipt_date": _norm_date_str(first.get("receipt_date")),
            "status": _norm_str(first.get("status")) or "received",
        }
        for rec in records:
            p = rec.normalized_payload or {}
            ln = _to_int(p.get("line_number"))
            if ln is not None:
                lines_by_num[ln] = {
                    "line_number": ln,
                    "po_line_number_ref": _to_int(p.get("po_line_number_ref")),
                    "item_reference": _norm_str(p.get("item_reference")),
                    "received_quantity": _norm_dec_str(p.get("received_quantity")),
                    "unit_of_measure": _norm_str(p.get("unit_of_measure")),
                    "receipt_date": _norm_date_str(p.get("receipt_date")),
                }
    elif document_type == FinancialDocumentType.INVOICE:
        subtype = _norm_str(first.get("document_subtype")) or InvoiceSubtype.STANDARD_INVOICE.value
        direction = (
            FinancialDirection.CREDIT.value
            if subtype == InvoiceSubtype.CREDIT_NOTE.value
            else FinancialDirection.DEBIT.value
        )
        header = {
            "invoice_number": _norm_str(first.get("invoice_number")),
            "document_subtype": subtype,
            "financial_direction": direction,
            "po_number_ref": _norm_str(first.get("po_number_ref")),
            "gr_number_ref": _norm_str(first.get("gr_number_ref")),
            "vendor_code_raw": _norm_str(first.get("vendor_code_raw")),
            "vendor_name_raw": _norm_str(first.get("vendor_name_raw")),
            "currency": (_norm_str(first.get("currency")) or "").upper(),
            "subtotal_amount": _norm_dec_str(first.get("subtotal_amount")),
            "tax_amount": _norm_dec_str(first.get("tax_amount")),
            "total_amount": _norm_dec_str(first.get("total_amount")),
            "invoice_date": _norm_date_str(first.get("invoice_date")),
            "due_date": _norm_date_str(first.get("due_date")),
            "status": _norm_str(first.get("status")) or "open",
        }
        for rec in records:
            p = rec.normalized_payload or {}
            ln = _to_int(p.get("line_number"))
            if ln is not None:
                lines_by_num[ln] = {
                    "line_number": ln,
                    "po_line_number_ref": _to_int(p.get("po_line_number_ref")),
                    "description": _norm_str(p.get("description")),
                    "quantity": _norm_dec_str(p.get("quantity")),
                    "unit_price": _norm_dec_str(p.get("unit_price")),
                    "tax_amount": _norm_dec_str(p.get("line_tax_amount")),
                    "line_total": _norm_dec_str(p.get("line_total")),
                }
    else:  # PAYMENT
        header = {
            "payment_reference": _norm_str(first.get("payment_reference")),
            "invoice_number_ref": _norm_str(first.get("invoice_number_ref")),
            "vendor_code_raw": _norm_str(first.get("vendor_code_raw")),
            "vendor_name_raw": _norm_str(first.get("vendor_name_raw")),
            "currency": (_norm_str(first.get("currency")) or "").upper(),
            "amount": _norm_dec_str(first.get("amount")),
            "payment_date": _norm_date_str(first.get("payment_date")),
            "payment_method": _norm_str(first.get("payment_method")),
            "status": _norm_str(first.get("status")) or "posted",
        }

    return {
        "header": header,
        "lines": [lines_by_num[k] for k in sorted(lines_by_num)],
    }


def _snapshot_from_existing_doc(
    document_type: FinancialDocumentType,
    doc: PurchaseOrder | GoodsReceipt | Invoice | Payment,
) -> dict[str, Any]:
    lines: list[dict[str, Any]] = []
    if document_type == FinancialDocumentType.PURCHASE_ORDER:
        assert isinstance(doc, PurchaseOrder)
        header = {
            "po_number": doc.po_number,
            "vendor_code_raw": doc.vendor_code_raw,
            "vendor_name_raw": doc.vendor_name_raw,
            "currency": doc.currency,
            "total_amount": _norm_dec_str(doc.total_amount),
            "tax_amount": _norm_dec_str(doc.tax_amount),
            "order_date": _norm_date_str(doc.order_date),
            "expected_delivery_date": _norm_date_str(doc.expected_delivery_date),
            "status": doc.status,
        }
        for line in sorted(doc.lines, key=lambda item: item.line_number):
            lines.append(
                {
                    "line_number": line.line_number,
                    "item_reference": line.item_reference,
                    "description": line.description,
                    "quantity": _norm_dec_str(line.quantity),
                    "unit_of_measure": line.unit_of_measure,
                    "unit_price": _norm_dec_str(line.unit_price),
                    "tax_amount": _norm_dec_str(line.tax_amount),
                    "line_total": _norm_dec_str(line.line_total),
                }
            )
    elif document_type == FinancialDocumentType.GOODS_RECEIPT:
        assert isinstance(doc, GoodsReceipt)
        header = {
            "gr_number": doc.gr_number,
            "po_number_ref": doc.po_number_ref,
            "vendor_code_raw": doc.vendor_code_raw,
            "vendor_name_raw": doc.vendor_name_raw,
            "receipt_date": _norm_date_str(doc.receipt_date),
            "status": doc.status,
        }
        for line in sorted(doc.lines, key=lambda item: item.line_number):
            lines.append(
                {
                    "line_number": line.line_number,
                    "po_line_number_ref": line.po_line_number_ref,
                    "item_reference": line.item_reference,
                    "received_quantity": _norm_dec_str(line.received_quantity),
                    "unit_of_measure": line.unit_of_measure,
                    "receipt_date": _norm_date_str(line.receipt_date),
                }
            )
    elif document_type == FinancialDocumentType.INVOICE:
        assert isinstance(doc, Invoice)
        header = {
            "invoice_number": doc.invoice_number,
            "document_subtype": doc.document_subtype.value,
            "financial_direction": doc.financial_direction.value,
            "po_number_ref": doc.po_number_ref,
            "gr_number_ref": doc.gr_number_ref,
            "vendor_code_raw": doc.vendor_code_raw,
            "vendor_name_raw": doc.vendor_name_raw,
            "currency": doc.currency,
            "subtotal_amount": _norm_dec_str(doc.subtotal_amount),
            "tax_amount": _norm_dec_str(doc.tax_amount),
            "total_amount": _norm_dec_str(doc.total_amount),
            "invoice_date": _norm_date_str(doc.invoice_date),
            "due_date": _norm_date_str(doc.due_date),
            "status": doc.status,
        }
        for line in sorted(doc.lines, key=lambda item: item.line_number):
            lines.append(
                {
                    "line_number": line.line_number,
                    "po_line_number_ref": line.po_line_number_ref,
                    "description": line.description,
                    "quantity": _norm_dec_str(line.quantity),
                    "unit_price": _norm_dec_str(line.unit_price),
                    "tax_amount": _norm_dec_str(line.tax_amount),
                    "line_total": _norm_dec_str(line.line_total),
                }
            )
    else:
        assert isinstance(doc, Payment)
        header = {
            "payment_reference": doc.payment_reference,
            "invoice_number_ref": doc.invoice_number_ref,
            "vendor_code_raw": doc.vendor_code_raw,
            "vendor_name_raw": doc.vendor_name_raw,
            "currency": doc.currency,
            "amount": _norm_dec_str(doc.amount),
            "payment_date": _norm_date_str(doc.payment_date),
            "payment_method": doc.payment_method,
            "status": doc.status,
        }

    return {"header": header, "lines": lines}


def _compute_diff_summary(
    original: dict[str, Any],
    proposed: dict[str, Any],
) -> dict[str, Any]:
    header_changes: dict[str, dict[str, Any]] = {}
    orig_h = original.get("header", {})
    prop_h = proposed.get("header", {})
    for key in sorted(set(orig_h) | set(prop_h)):
        if orig_h.get(key) != prop_h.get(key):
            header_changes[key] = {"old": orig_h.get(key), "new": prop_h.get(key)}

    orig_lines = {line["line_number"]: line for line in original.get("lines", [])}
    prop_lines = {line["line_number"]: line for line in proposed.get("lines", [])}

    added_lines = [prop_lines[ln] for ln in sorted(prop_lines) if ln not in orig_lines]
    modified_lines = [
        {"line_number": ln, "old": orig_lines[ln], "new": prop_lines[ln]}
        for ln in sorted(prop_lines)
        if ln in orig_lines and orig_lines[ln] != prop_lines[ln]
    ]
    return {
        "header_changes": header_changes,
        "added_lines": added_lines,
        "modified_lines": modified_lines,
    }


class TransactionCommitService:
    """Atomically claims validated batches and commits financial documents."""

    def __init__(
        self,
        *,
        import_repo: ImportRepository | None = None,
        commit_repo: TransactionCommitRepository | None = None,
        vendor_service: VendorResolutionService | None = None,
        linking_service: DocumentLinkingService | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self.import_repo = import_repo or ImportRepository()
        self.commit_repo = commit_repo or TransactionCommitRepository()
        self.vendor_service = vendor_service or VendorResolutionService()
        self.linking_service = linking_service or DocumentLinkingService()
        self.audit_repo = audit_repo or AuditRepository()

    def commit_batch(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> CommitBatchResult:
        """Commit eligible VALID ImportRecords of a VALIDATED (or retryable FAILED) batch."""
        batch = self.import_repo.get_batch_for_workspace(
            db, workspace_id=workspace_id, batch_id=batch_id
        )
        if batch is None:
            raise NotFoundException("Import batch not found.", code="IMPORT_BATCH_NOT_FOUND")

        claimed = self.commit_repo.claim_batch_for_commit(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            started_at=datetime.now(UTC),
        )
        if not claimed:
            db.rollback()
            raise ConflictException(
                "Import batch is already committing or not eligible for commit.",
                code="INVALID_BATCH_STATUS",
            )
        db.commit()

        document_type = batch.document_type
        documents_created = 0
        lines_added = 0
        change_sets_created = 0
        vendor_cases_created = 0
        group_errors: list[str] = []

        try:
            records = self.commit_repo.list_eligible_valid_records(
                db, workspace_id=workspace_id, batch_id=batch_id
            )

            # Deterministic grouping preserving first-seen document order.
            # For INVOICE, merge groups whose vendor hints resolve to the same vendor_id.
            raw_groups: dict[tuple[str, ...], list[ImportRecord]] = {}
            for rec in records:
                key = _group_key_for_record(document_type, rec.normalized_payload or {})
                raw_groups.setdefault(key, []).append(rec)

            groups_to_commit: list[tuple[tuple[str, ...], list[ImportRecord], uuid.UUID | None]] = []
            if document_type == FinancialDocumentType.INVOICE:
                merged_invoice_groups: dict[
                    tuple[uuid.UUID, str, str], list[ImportRecord]
                ] = {}
                for key, group_records in raw_groups.items():
                    first_p = group_records[0].normalized_payload or {}
                    try:
                        vres = self.vendor_service.resolve_for_records(
                            db,
                            workspace_id=workspace_id,
                            batch_id=batch_id,
                            vendor_code_raw=_norm_str(first_p.get("vendor_code_raw")),
                            vendor_name_raw=_norm_str(first_p.get("vendor_name_raw")),
                            records=group_records,
                        )
                        if not vres.resolved or vres.vendor is None:
                            db.commit()
                            vendor_cases_created += 1
                            continue
                        db.commit()
                        inv_num = str(first_p["invoice_number"]).strip()
                        subtype = (
                            _norm_str(first_p.get("document_subtype"))
                            or InvoiceSubtype.STANDARD_INVOICE.value
                        )
                        mkey = (vres.vendor.id, inv_num, subtype)
                        merged_invoice_groups.setdefault(mkey, []).extend(group_records)
                    except Exception as exc:
                        db.rollback()
                        group_errors.append(f"{key[-2]}: {str(exc)[:200]}")

                for (vid, inv_num, subtype), recs in merged_invoice_groups.items():
                    groups_to_commit.append(
                        (("invoice", str(vid), inv_num, subtype), recs, vid)
                    )
            else:
                for key, group_records in raw_groups.items():
                    groups_to_commit.append((key, group_records, None))

            for key, group_records, resolved_vendor_id in groups_to_commit:
                created_doc: PurchaseOrder | GoodsReceipt | Invoice | Payment | None = None
                updated_doc: GoodsReceipt | Invoice | None = None
                try:
                    outcome = self._commit_document_group(
                        db,
                        workspace_id=workspace_id,
                        batch_id=batch_id,
                        document_type=document_type,
                        records=group_records,
                        pre_resolved_vendor_id=resolved_vendor_id,
                    )
                    db.commit()
                    documents_created += outcome["documents_created"]
                    lines_added += outcome["lines_added"]
                    change_sets_created += outcome["change_sets_created"]
                    vendor_cases_created += outcome["vendor_cases_created"]
                    created_doc = outcome.get("created_doc")
                    updated_doc = outcome.get("updated_doc")
                except Exception as exc:
                    db.rollback()
                    group_errors.append(f"{key[-1]}: {str(exc)[:200]}")

                if created_doc is not None:
                    try:
                        self.linking_service.link_document(
                            db,
                            workspace_id=workspace_id,
                            document_type=document_type,
                            document=created_doc,
                        )
                        self.linking_service.back_link_for_document(
                            db,
                            workspace_id=workspace_id,
                            document_type=document_type,
                            document=created_doc,
                        )
                        db.commit()
                    except Exception:
                        db.rollback()
                elif updated_doc is not None and document_type in (
                    FinancialDocumentType.GOODS_RECEIPT,
                    FinancialDocumentType.INVOICE,
                ):
                    try:
                        self.linking_service.link_lines_for_matched_po(
                            db,
                            workspace_id=workspace_id,
                            document_type=document_type,
                            document=updated_doc,
                        )
                        db.commit()
                    except Exception:
                        db.rollback()

            counts = self.commit_repo.recompute_batch_counts(
                db, workspace_id=workspace_id, batch_id=batch_id
            )
            refreshed_batch = self.import_repo.get_batch_for_workspace(
                db, workspace_id=workspace_id, batch_id=batch_id
            )
            assert refreshed_batch is not None

            refreshed_batch.total_rows = counts["total_rows"]
            refreshed_batch.valid_rows = counts["valid_rows"]
            refreshed_batch.invalid_rows = counts["invalid_rows"]
            refreshed_batch.persisted_rows = counts["persisted_rows"]
            refreshed_batch.skipped_rows = counts["skipped_rows"]
            refreshed_batch.conflict_rows = counts["conflict_rows"]
            refreshed_batch.completed_at = datetime.now(UTC)

            if group_errors and counts["persisted_rows"] == 0 and counts["skipped_rows"] == 0:
                final_status = ImportBatchStatus.FAILED
                refreshed_batch.error_summary = "; ".join(group_errors)[:500]
            elif group_errors or counts["invalid_rows"] > 0 or counts["conflict_rows"] > 0:
                final_status = ImportBatchStatus.COMPLETED_WITH_ERRORS
                if group_errors:
                    refreshed_batch.error_summary = "; ".join(group_errors)[:500]
            else:
                final_status = ImportBatchStatus.COMPLETED

            refreshed_batch.status = final_status
            self.audit_repo.record_event(
                db,
                event_type=(
                    "import.batch_commit_failed"
                    if final_status == ImportBatchStatus.FAILED
                    else "import.batch_committed"
                ),
                actor_user_id=actor.id,
                workspace_id=workspace_id,
                target_type="import_batch",
                target_id=str(batch_id),
                metadata_json={
                    "status": final_status.value,
                    "documents_created": documents_created,
                    "lines_added": lines_added,
                    "change_sets_created": change_sets_created,
                    "vendor_cases_created": vendor_cases_created,
                    **counts,
                },
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            failed_batch = self.import_repo.get_batch_for_workspace(
                db, workspace_id=workspace_id, batch_id=batch_id
            )
            if failed_batch is not None and failed_batch.status == ImportBatchStatus.IMPORTING:
                failed_batch.status = ImportBatchStatus.FAILED
                failed_batch.error_summary = str(exc)[:500]
                failed_batch.completed_at = datetime.now(UTC)
                self.audit_repo.record_event(
                    db,
                    event_type="import.batch_commit_failed",
                    actor_user_id=actor.id,
                    workspace_id=workspace_id,
                    target_type="import_batch",
                    target_id=str(batch_id),
                    metadata_json={"error": str(exc)[:200]},
                    correlation_id=correlation_id,
                    ip_address=ip_address,
                )
                db.commit()
            raise

        return CommitBatchResult(
            batch_id=batch_id,
            status=final_status,
            total_rows=counts["total_rows"],
            persisted_rows=counts["persisted_rows"],
            skipped_rows=counts["skipped_rows"],
            conflict_rows=counts["conflict_rows"],
            invalid_rows=counts["invalid_rows"],
            documents_created=documents_created,
            lines_added=lines_added,
            change_sets_created=change_sets_created,
            vendor_cases_created=vendor_cases_created,
            group_errors=group_errors,
        )

    def _commit_document_group(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        document_type: FinancialDocumentType,
        records: list[ImportRecord],
        pre_resolved_vendor_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        # Re-attach records inside the current group transaction
        managed_records = [
            db.merge(rec, load=True) for rec in records
        ]
        managed_records = [
            rec for rec in managed_records if rec.status == ImportRecordStatus.VALID
        ]
        if not managed_records:
            return {
                "documents_created": 0,
                "lines_added": 0,
                "change_sets_created": 0,
                "vendor_cases_created": 0,
            }

        if pre_resolved_vendor_id is not None:
            vendor_id = pre_resolved_vendor_id
        else:
            first_payload = managed_records[0].normalized_payload or {}
            vendor_res = self.vendor_service.resolve_for_records(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                vendor_code_raw=_norm_str(first_payload.get("vendor_code_raw")),
                vendor_name_raw=_norm_str(first_payload.get("vendor_name_raw")),
                records=managed_records,
            )
            if not vendor_res.resolved or vendor_res.vendor is None:
                return {
                    "documents_created": 0,
                    "lines_added": 0,
                    "change_sets_created": 0,
                    "vendor_cases_created": 1,
                }
            vendor_id = vendor_res.vendor.id

        proposed = _extract_proposed_snapshot(document_type, managed_records)
        existing_doc = self._lock_existing_document(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            vendor_id=vendor_id,
            header=proposed["header"],
        )

        if existing_doc is None:
            created_doc = self._create_new_document(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                document_type=document_type,
                vendor_id=vendor_id,
                proposed=proposed,
                records=managed_records,
            )
            return {
                "documents_created": 1,
                "lines_added": len(proposed["lines"]),
                "change_sets_created": 0,
                "vendor_cases_created": 0,
                "created_doc": created_doc,
            }

        original = _snapshot_from_existing_doc(document_type, existing_doc)
        diff = _compute_diff_summary(original, proposed)

        # Exact duplicate: header matches and no new or modified lines
        if not diff["header_changes"] and not diff["modified_lines"] and not diff["added_lines"]:
            for rec in managed_records:
                rec.status = ImportRecordStatus.DUPLICATE_SKIPPED
                rec.conflict_reason = None
            return {
                "documents_created": 0,
                "lines_added": 0,
                "change_sets_created": 0,
                "vendor_cases_created": 0,
            }

        # Purely additive lines on an existing document (header matches, no modified lines)
        if not diff["header_changes"] and not diff["modified_lines"] and diff["added_lines"]:
            added_count = self._append_lines_to_document(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                document_type=document_type,
                existing_doc=existing_doc,
                added_lines=diff["added_lines"],
                records=managed_records,
            )
            return {
                "documents_created": 0,
                "lines_added": added_count,
                "change_sets_created": 0,
                "vendor_cases_created": 0,
                "updated_doc": (
                    existing_doc
                    if isinstance(existing_doc, (GoodsReceipt, Invoice))
                    else None
                ),
            }

        # Changed existing document -> DocumentChangeSet (never overwrite silently)
        pending_cs = self.commit_repo.get_pending_change_set(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            document_id=existing_doc.id,
        )
        if pending_cs is not None:
            reason = (
                f"Existing pending change set {pending_cs.id} already awaits review "
                "for this document."
            )
            for rec in managed_records:
                rec.status = ImportRecordStatus.CONFLICT_PENDING
                rec.conflict_reason = reason
            return {
                "documents_created": 0,
                "lines_added": 0,
                "change_sets_created": 0,
                "vendor_cases_created": 0,
            }

        rejected_sets = self.commit_repo.list_rejected_change_sets(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            document_id=existing_doc.id,
        )
        for rej in rejected_sets:
            if rej.proposed_snapshot_json == proposed:
                for rec in managed_records:
                    rec.status = ImportRecordStatus.DUPLICATE_SKIPPED
                    rec.conflict_reason = (
                        f"Identical proposed update was previously rejected (change set {rej.id})."
                    )
                return {
                    "documents_created": 0,
                    "lines_added": 0,
                    "change_sets_created": 0,
                    "vendor_cases_created": 0,
                }

        change_set = DocumentChangeSet(
            workspace_id=workspace_id,
            import_batch_id=batch_id,
            document_type=document_type,
            purchase_order_id=(
                existing_doc.id
                if document_type == FinancialDocumentType.PURCHASE_ORDER
                else None
            ),
            goods_receipt_id=(
                existing_doc.id
                if document_type == FinancialDocumentType.GOODS_RECEIPT
                else None
            ),
            invoice_id=(
                existing_doc.id
                if document_type == FinancialDocumentType.INVOICE
                else None
            ),
            payment_id=(
                existing_doc.id
                if document_type == FinancialDocumentType.PAYMENT
                else None
            ),
            base_revision_number=existing_doc.revision_number,
            status=ChangeSetStatus.PENDING,
            original_snapshot_json=original,
            proposed_snapshot_json=proposed,
            diff_summary_json=diff,
        )
        db.add(change_set)
        db.flush()

        conflict_msg = (
            f"Proposed update conflicts with committed document revision "
            f"{existing_doc.revision_number} (change set {change_set.id})."
        )
        for rec in managed_records:
            rec.status = ImportRecordStatus.CONFLICT_PENDING
            rec.conflict_reason = conflict_msg
            self.commit_repo.link_record_to_change_set_if_absent(
                db,
                workspace_id=workspace_id,
                change_set_id=change_set.id,
                record=rec,
            )

        return {
            "documents_created": 0,
            "lines_added": 0,
            "change_sets_created": 1,
            "vendor_cases_created": 0,
        }

    def _lock_existing_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        vendor_id: uuid.UUID,
        header: dict[str, Any],
    ) -> PurchaseOrder | GoodsReceipt | Invoice | Payment | None:
        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            return self.commit_repo.get_purchase_order_for_update(
                db, workspace_id=workspace_id, po_number=header["po_number"]
            )
        if document_type == FinancialDocumentType.GOODS_RECEIPT:
            return self.commit_repo.get_goods_receipt_for_update(
                db, workspace_id=workspace_id, gr_number=header["gr_number"]
            )
        if document_type == FinancialDocumentType.INVOICE:
            return self.commit_repo.get_invoice_for_update(
                db,
                workspace_id=workspace_id,
                vendor_id=vendor_id,
                invoice_number=header["invoice_number"],
                document_subtype=InvoiceSubtype(header["document_subtype"]),
            )
        return self.commit_repo.get_payment_for_update(
            db, workspace_id=workspace_id, payment_reference=header["payment_reference"]
        )

    def _create_new_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        document_type: FinancialDocumentType,
        vendor_id: uuid.UUID,
        proposed: dict[str, Any],
        records: list[ImportRecord],
    ) -> PurchaseOrder | GoodsReceipt | Invoice | Payment:
        h = proposed["header"]
        lines = proposed["lines"]
        rec_by_line = {
            _to_int((rec.normalized_payload or {}).get("line_number")): rec
            for rec in records
        }
        primary_rec = records[0]

        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            doc: PurchaseOrder | GoodsReceipt | Invoice | Payment = PurchaseOrder(
                workspace_id=workspace_id,
                vendor_id=vendor_id,
                import_batch_id=batch_id,
                import_record_id=primary_rec.id,
                po_number=h["po_number"],
                vendor_code_raw=h["vendor_code_raw"],
                vendor_name_raw=h["vendor_name_raw"],
                currency=h["currency"],
                total_amount=_to_decimal(h["total_amount"]),
                tax_amount=_to_decimal(h["tax_amount"]),
                order_date=_to_date(h["order_date"]),
                expected_delivery_date=_to_date(h["expected_delivery_date"]),
                status=h["status"],
                revision_number=1,
            )
            db.add(doc)
            db.flush()
            for line in lines:
                line_rec = rec_by_line.get(line["line_number"], primary_rec)
                db.add(
                    PurchaseOrderLine(
                        workspace_id=workspace_id,
                        purchase_order_id=doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        item_reference=line["item_reference"],
                        description=line["description"],
                        quantity=_to_decimal(line["quantity"]),
                        unit_of_measure=line["unit_of_measure"],
                        unit_price=_to_decimal(line["unit_price"]),
                        tax_amount=_to_decimal(line["tax_amount"]),
                        line_total=_to_decimal(line["line_total"]),
                    )
                )
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            doc = GoodsReceipt(
                workspace_id=workspace_id,
                vendor_id=vendor_id,
                import_batch_id=batch_id,
                import_record_id=primary_rec.id,
                gr_number=h["gr_number"],
                po_number_ref=h["po_number_ref"],
                vendor_code_raw=h["vendor_code_raw"],
                vendor_name_raw=h["vendor_name_raw"],
                receipt_date=_to_date(h["receipt_date"]),
                status=h["status"],
                revision_number=1,
            )
            db.add(doc)
            db.flush()
            for line in lines:
                line_rec = rec_by_line.get(line["line_number"], primary_rec)
                db.add(
                    GoodsReceiptLine(
                        workspace_id=workspace_id,
                        goods_receipt_id=doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        po_line_number_ref=line["po_line_number_ref"],
                        item_reference=line["item_reference"],
                        received_quantity=_to_decimal(line["received_quantity"]),
                        unit_of_measure=line["unit_of_measure"],
                        receipt_date=_to_date(line["receipt_date"]),
                    )
                )
        elif document_type == FinancialDocumentType.INVOICE:
            doc = Invoice(
                workspace_id=workspace_id,
                vendor_id=vendor_id,
                import_batch_id=batch_id,
                import_record_id=primary_rec.id,
                invoice_number=h["invoice_number"],
                document_subtype=InvoiceSubtype(h["document_subtype"]),
                financial_direction=FinancialDirection(h["financial_direction"]),
                po_number_ref=h["po_number_ref"],
                gr_number_ref=h["gr_number_ref"],
                vendor_code_raw=h["vendor_code_raw"],
                vendor_name_raw=h["vendor_name_raw"],
                currency=h["currency"],
                subtotal_amount=_to_decimal(h["subtotal_amount"]),
                tax_amount=_to_decimal(h["tax_amount"]),
                total_amount=_to_decimal(h["total_amount"]),
                invoice_date=_to_date(h["invoice_date"]),
                due_date=_to_date(h["due_date"]),
                status=h["status"],
                revision_number=1,
            )
            db.add(doc)
            db.flush()
            for line in lines:
                line_rec = rec_by_line.get(line["line_number"], primary_rec)
                db.add(
                    InvoiceLine(
                        workspace_id=workspace_id,
                        invoice_id=doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        po_line_number_ref=line["po_line_number_ref"],
                        description=line["description"],
                        quantity=_to_decimal(line["quantity"]),
                        unit_price=_to_decimal(line["unit_price"]),
                        tax_amount=_to_decimal(line["tax_amount"]),
                        line_total=_to_decimal(line["line_total"]),
                    )
                )
        else:
            doc = Payment(
                workspace_id=workspace_id,
                vendor_id=vendor_id,
                import_batch_id=batch_id,
                import_record_id=primary_rec.id,
                payment_reference=h["payment_reference"],
                invoice_number_ref=h["invoice_number_ref"],
                vendor_code_raw=h["vendor_code_raw"],
                vendor_name_raw=h["vendor_name_raw"],
                currency=h["currency"],
                amount=_to_decimal(h["amount"]),
                payment_date=_to_date(h["payment_date"]),
                payment_method=h["payment_method"],
                status=h["status"],
                revision_number=1,
            )
            db.add(doc)
            db.flush()

        for idx, rec in enumerate(records):
            db.add(
                FinancialDocumentRevision(
                    workspace_id=workspace_id,
                    document_type=document_type,
                    document_id=doc.id,
                    import_batch_id=batch_id,
                    import_record_id=rec.id,
                    revision_number=1,
                    change_type=(
                        DocumentChangeType.CREATED if idx == 0 else DocumentChangeType.LINE_ADDED
                    ),
                    snapshot_json=proposed,
                )
            )
            rec.status = ImportRecordStatus.PERSISTED
            rec.conflict_reason = None
        return doc

    def _append_lines_to_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        document_type: FinancialDocumentType,
        existing_doc: PurchaseOrder | GoodsReceipt | Invoice | Payment,
        added_lines: list[dict[str, Any]],
        records: list[ImportRecord],
    ) -> int:
        rec_by_line = {
            _to_int((rec.normalized_payload or {}).get("line_number")): rec
            for rec in records
        }
        added_line_nums = {line["line_number"] for line in added_lines}

        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            assert isinstance(existing_doc, PurchaseOrder)
            for line in added_lines:
                line_rec = rec_by_line[line["line_number"]]
                db.add(
                    PurchaseOrderLine(
                        workspace_id=workspace_id,
                        purchase_order_id=existing_doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        item_reference=line["item_reference"],
                        description=line["description"],
                        quantity=_to_decimal(line["quantity"]),
                        unit_of_measure=line["unit_of_measure"],
                        unit_price=_to_decimal(line["unit_price"]),
                        tax_amount=_to_decimal(line["tax_amount"]),
                        line_total=_to_decimal(line["line_total"]),
                    )
                )
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            assert isinstance(existing_doc, GoodsReceipt)
            for line in added_lines:
                line_rec = rec_by_line[line["line_number"]]
                db.add(
                    GoodsReceiptLine(
                        workspace_id=workspace_id,
                        goods_receipt_id=existing_doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        po_line_number_ref=line["po_line_number_ref"],
                        item_reference=line["item_reference"],
                        received_quantity=_to_decimal(line["received_quantity"]),
                        unit_of_measure=line["unit_of_measure"],
                        receipt_date=_to_date(line["receipt_date"]),
                    )
                )
        elif document_type == FinancialDocumentType.INVOICE:
            assert isinstance(existing_doc, Invoice)
            for line in added_lines:
                line_rec = rec_by_line[line["line_number"]]
                db.add(
                    InvoiceLine(
                        workspace_id=workspace_id,
                        invoice_id=existing_doc.id,
                        import_batch_id=batch_id,
                        import_record_id=line_rec.id,
                        line_number=line["line_number"],
                        po_line_number_ref=line["po_line_number_ref"],
                        description=line["description"],
                        quantity=_to_decimal(line["quantity"]),
                        unit_price=_to_decimal(line["unit_price"]),
                        tax_amount=_to_decimal(line["tax_amount"]),
                        line_total=_to_decimal(line["line_total"]),
                    )
                )

        existing_doc.revision_number += 1
        db.flush()
        updated_snapshot = _snapshot_from_existing_doc(document_type, existing_doc)

        for rec in records:
            ln = _to_int((rec.normalized_payload or {}).get("line_number"))
            if ln in added_line_nums:
                db.add(
                    FinancialDocumentRevision(
                        workspace_id=workspace_id,
                        document_type=document_type,
                        document_id=existing_doc.id,
                        import_batch_id=batch_id,
                        import_record_id=rec.id,
                        revision_number=existing_doc.revision_number,
                        change_type=DocumentChangeType.LINE_ADDED,
                        snapshot_json=updated_snapshot,
                    )
                )
                rec.status = ImportRecordStatus.PERSISTED
                rec.conflict_reason = None
            else:
                rec.status = ImportRecordStatus.DUPLICATE_SKIPPED
                rec.conflict_reason = None

        return len(added_lines)
