"""Deterministic document linking, back-linking, and append-only history service (WP-06.3)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.models.financial import (
    GoodsReceipt,
    Invoice,
    Payment,
    PurchaseOrder,
)
from app.models.financial_enums import (
    DocumentLinkMethod,
    DocumentLinkSource,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
)
from app.models.transaction_linking import (
    DocumentLinkHistory,
    DocumentLinkState,
    InvoiceGoodsReceiptLink,
)
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.document_linking_repo import DocumentLinkingRepository

_GR_REF_SPLIT_RE = re.compile(r"[,;]+")


def normalize_reference(raw: str | None) -> str | None:
    """Normalize an external reference string without mutating stored raw values."""
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def split_gr_references(raw: str | None) -> list[str]:
    """Parse single or comma/semicolon-separated GR references deterministically."""
    if not raw:
        return []
    seen: set[str] = set()
    refs: list[str] = []
    for part in _GR_REF_SPLIT_RE.split(raw):
        cleaned = part.strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            refs.append(cleaned)
    return refs


@dataclass(frozen=True)
class LinkEvaluationResult:
    """Outcome of evaluating one relationship for a document."""

    link_type: DocumentLinkType
    status: DocumentLinkStatus
    history_recorded: bool


class DocumentLinkingService:
    """Establishes deterministic workspace-scoped relationships and append-only history."""

    def __init__(
        self,
        *,
        linking_repo: DocumentLinkingRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self.linking_repo = linking_repo or DocumentLinkingRepository()
        self.audit_repo = audit_repo or AuditRepository()

    def link_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document: PurchaseOrder | GoodsReceipt | Invoice | Payment,
        method: DocumentLinkMethod = DocumentLinkMethod.EXACT_REF,
    ) -> list[LinkEvaluationResult]:
        """Evaluate and persist deterministic relationships for a committed document."""
        results: list[LinkEvaluationResult] = []
        if document_type == FinancialDocumentType.GOODS_RECEIPT:
            assert isinstance(document, GoodsReceipt)
            results.append(
                self._link_gr_to_po(db, workspace_id=workspace_id, gr=document, method=method)
            )
        elif document_type == FinancialDocumentType.INVOICE:
            assert isinstance(document, Invoice)
            results.append(
                self._link_invoice_to_po(
                    db, workspace_id=workspace_id, invoice=document, method=method
                )
            )
            results.append(
                self._link_invoice_to_gr(
                    db, workspace_id=workspace_id, invoice=document, method=method
                )
            )
        elif document_type == FinancialDocumentType.PAYMENT:
            assert isinstance(document, Payment)
            results.append(
                self._link_payment_to_invoice(
                    db, workspace_id=workspace_id, payment=document, method=method
                )
            )
        return results

    def link_lines_for_matched_po(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document: GoodsReceipt | Invoice,
    ) -> None:
        """Link newly appended GR/Invoice lines when header is already matched to a PO."""
        if document.purchase_order_id is None:
            return
        po = db.get(PurchaseOrder, document.purchase_order_id)
        if po is None or po.workspace_id != workspace_id:
            return
        db.refresh(po, ["lines"])
        db.refresh(document, ["lines"])
        if document_type == FinancialDocumentType.GOODS_RECEIPT:
            assert isinstance(document, GoodsReceipt)
            self._link_gr_lines_to_po_lines(gr=document, po=po)
        elif document_type == FinancialDocumentType.INVOICE:
            assert isinstance(document, Invoice)
            self._link_invoice_lines_to_po_lines(invoice=document, po=po)

    def back_link_for_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document: PurchaseOrder | GoodsReceipt | Invoice | Payment,
    ) -> list[LinkEvaluationResult]:
        """Re-evaluate unresolved downstream documents referencing a newly committed target."""
        results: list[LinkEvaluationResult] = []
        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            assert isinstance(document, PurchaseOrder)
            for gr in self.linking_repo.list_unresolved_grs_for_po_ref(
                db, workspace_id=workspace_id, po_number=document.po_number
            ):
                results.append(
                    self._link_gr_to_po(
                        db,
                        workspace_id=workspace_id,
                        gr=gr,
                        method=DocumentLinkMethod.BACK_LINK,
                    )
                )
            for inv in self.linking_repo.list_unresolved_invoices_for_po_ref(
                db, workspace_id=workspace_id, po_number=document.po_number
            ):
                results.append(
                    self._link_invoice_to_po(
                        db,
                        workspace_id=workspace_id,
                        invoice=inv,
                        method=DocumentLinkMethod.BACK_LINK,
                    )
                )
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            assert isinstance(document, GoodsReceipt)
            target_norm = document.gr_number.strip().casefold()
            for inv in self.linking_repo.list_unresolved_invoices_for_gr_backlink(
                db, workspace_id=workspace_id
            ):
                refs = [r.casefold() for r in split_gr_references(inv.gr_number_ref)]
                if target_norm in refs:
                    results.append(
                        self._link_invoice_to_gr(
                            db,
                            workspace_id=workspace_id,
                            invoice=inv,
                            method=DocumentLinkMethod.BACK_LINK,
                        )
                    )
        elif document_type == FinancialDocumentType.INVOICE:
            assert isinstance(document, Invoice)
            for pay in self.linking_repo.list_unresolved_payments_for_invoice_ref(
                db, workspace_id=workspace_id, invoice_number=document.invoice_number
            ):
                results.append(
                    self._link_payment_to_invoice(
                        db,
                        workspace_id=workspace_id,
                        payment=pay,
                        method=DocumentLinkMethod.BACK_LINK,
                    )
                )
        return results

    def _link_gr_to_po(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        gr: GoodsReceipt,
        method: DocumentLinkMethod,
    ) -> LinkEvaluationResult:
        existing_state = self.linking_repo.get_link_state_for_update(
            db,
            workspace_id=workspace_id,
            link_type=DocumentLinkType.GR_TO_PO,
            goods_receipt_id=gr.id,
        )
        if (
            existing_state is not None
            and existing_state.status
            in (DocumentLinkStatus.MATCHED, DocumentLinkStatus.MANUALLY_LINKED)
            and gr.purchase_order_id is not None
        ):
            return LinkEvaluationResult(
                link_type=DocumentLinkType.GR_TO_PO,
                status=existing_state.status,
                history_recorded=False,
            )

        ref = normalize_reference(gr.po_number_ref)
        if not ref:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=gr.id,
                external_reference=None,
                new_status=DocumentLinkStatus.NOT_APPLICABLE,
                method=method,
                reason="Goods Receipt has no PO reference.",
            )

        candidates = self.linking_repo.get_purchase_order_candidates(
            db, workspace_id=workspace_id, po_number_ref=ref
        )
        if not candidates:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=gr.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=method,
                reason=f"No Purchase Order found in workspace for reference '{ref}'.",
            )

        if len(candidates) > 1:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=gr.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(c.id) for c in candidates],
                reason=f"Multiple Purchase Orders ({len(candidates)}) matched reference '{ref}'.",
            )

        po = candidates[0]
        if po.vendor_id != gr.vendor_id:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.GR_TO_PO,
                goods_receipt_id=gr.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(po.id)],
                reason=(
                    f"Vendor mismatch between Goods Receipt '{gr.gr_number}' and "
                    f"Purchase Order '{po.po_number}'."
                ),
            )

        gr.purchase_order_id = po.id
        self._link_gr_lines_to_po_lines(gr=gr, po=po)

        return self._record_state_and_history(
            db,
            workspace_id=workspace_id,
            existing_state=existing_state,
            link_type=DocumentLinkType.GR_TO_PO,
            goods_receipt_id=gr.id,
            target_purchase_order_id=po.id,
            external_reference=ref,
            new_status=DocumentLinkStatus.MATCHED,
            method=method,
            reason=f"Matched Purchase Order '{po.po_number}' by exact reference and vendor.",
        )

    def _link_invoice_to_po(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice: Invoice,
        method: DocumentLinkMethod,
    ) -> LinkEvaluationResult:
        existing_state = self.linking_repo.get_link_state_for_update(
            db,
            workspace_id=workspace_id,
            link_type=DocumentLinkType.INVOICE_TO_PO,
            invoice_id=invoice.id,
        )
        if (
            existing_state is not None
            and existing_state.status
            in (DocumentLinkStatus.MATCHED, DocumentLinkStatus.MANUALLY_LINKED)
            and invoice.purchase_order_id is not None
        ):
            return LinkEvaluationResult(
                link_type=DocumentLinkType.INVOICE_TO_PO,
                status=existing_state.status,
                history_recorded=False,
            )

        ref = normalize_reference(invoice.po_number_ref)
        if not ref:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_PO,
                invoice_id=invoice.id,
                external_reference=None,
                new_status=DocumentLinkStatus.NOT_APPLICABLE,
                method=method,
                reason="Invoice has no PO reference.",
            )

        candidates = self.linking_repo.get_purchase_order_candidates(
            db, workspace_id=workspace_id, po_number_ref=ref
        )
        if not candidates:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_PO,
                invoice_id=invoice.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=method,
                reason=f"No Purchase Order found in workspace for reference '{ref}'.",
            )

        if len(candidates) > 1:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_PO,
                invoice_id=invoice.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(c.id) for c in candidates],
                reason=f"Multiple Purchase Orders ({len(candidates)}) matched reference '{ref}'.",
            )

        po = candidates[0]
        if po.vendor_id != invoice.vendor_id:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_PO,
                invoice_id=invoice.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(po.id)],
                reason=(
                    f"Vendor mismatch between Invoice '{invoice.invoice_number}' and "
                    f"Purchase Order '{po.po_number}'."
                ),
            )

        invoice.purchase_order_id = po.id
        self._link_invoice_lines_to_po_lines(invoice=invoice, po=po)

        return self._record_state_and_history(
            db,
            workspace_id=workspace_id,
            existing_state=existing_state,
            link_type=DocumentLinkType.INVOICE_TO_PO,
            invoice_id=invoice.id,
            target_purchase_order_id=po.id,
            external_reference=ref,
            new_status=DocumentLinkStatus.MATCHED,
            method=method,
            reason=f"Matched Purchase Order '{po.po_number}' by exact reference and vendor.",
        )

    def _link_invoice_to_gr(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice: Invoice,
        method: DocumentLinkMethod,
    ) -> LinkEvaluationResult:
        existing_state = self.linking_repo.get_link_state_for_update(
            db,
            workspace_id=workspace_id,
            link_type=DocumentLinkType.INVOICE_TO_GR,
            invoice_id=invoice.id,
        )
        if existing_state is not None and existing_state.status == DocumentLinkStatus.MANUALLY_LINKED:
            return LinkEvaluationResult(
                link_type=DocumentLinkType.INVOICE_TO_GR,
                status=existing_state.status,
                history_recorded=False,
            )
        if (
            method != DocumentLinkMethod.RELINK
            and existing_state is not None
            and existing_state.status == DocumentLinkStatus.MATCHED
        ):
            existing_links = self.linking_repo.list_invoice_gr_links(
                db, workspace_id=workspace_id, invoice_id=invoice.id
            )
            if existing_links:
                return LinkEvaluationResult(
                    link_type=DocumentLinkType.INVOICE_TO_GR,
                    status=existing_state.status,
                    history_recorded=False,
                )

        raw_ref = normalize_reference(invoice.gr_number_ref)
        refs = split_gr_references(raw_ref)
        if not refs:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_GR,
                invoice_id=invoice.id,
                external_reference=None,
                new_status=DocumentLinkStatus.NOT_APPLICABLE,
                method=method,
                reason="Invoice has no Goods Receipt reference.",
            )

        matched_grs: list[GoodsReceipt] = []
        missing_refs: list[str] = []
        ambiguous_candidates: list[str] = []
        mismatch_reasons: list[str] = []

        for ref in refs:
            candidates = self.linking_repo.get_goods_receipt_candidates(
                db, workspace_id=workspace_id, gr_number_ref=ref
            )
            if not candidates:
                missing_refs.append(ref)
                continue
            if len(candidates) > 1:
                ambiguous_candidates.extend(str(c.id) for c in candidates)
                mismatch_reasons.append(
                    f"Multiple Goods Receipts ({len(candidates)}) matched '{ref}'."
                )
                continue
            gr = candidates[0]
            if gr.vendor_id != invoice.vendor_id:
                ambiguous_candidates.append(str(gr.id))
                mismatch_reasons.append(
                    f"Vendor mismatch with Goods Receipt '{gr.gr_number}'."
                )
                continue
            if (
                invoice.purchase_order_id is not None
                and gr.purchase_order_id is not None
                and invoice.purchase_order_id != gr.purchase_order_id
            ):
                ambiguous_candidates.append(str(gr.id))
                mismatch_reasons.append(
                    f"Purchase Order mismatch with Goods Receipt '{gr.gr_number}'."
                )
                continue
            matched_grs.append(gr)

        if ambiguous_candidates:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_GR,
                invoice_id=invoice.id,
                external_reference=raw_ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=list(dict.fromkeys(ambiguous_candidates)),
                reason=" ".join(mismatch_reasons),
            )

        if missing_refs:
            # Do not mark MATCHED until all explicit GR references are resolved
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.INVOICE_TO_GR,
                invoice_id=invoice.id,
                external_reference=raw_ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=method,
                candidates_json=[str(g.id) for g in matched_grs] if matched_grs else None,
                reason=f"Missing Goods Receipt(s) for reference(s): {', '.join(missing_refs)}.",
            )

        for gr in matched_grs:
            self.linking_repo.ensure_invoice_gr_link(
                db,
                workspace_id=workspace_id,
                invoice_id=invoice.id,
                goods_receipt_id=gr.id,
                link_source=DocumentLinkSource.AUTO,
                notes=f"Linked automatically via reference '{raw_ref}'.",
            )

        return self._record_state_and_history(
            db,
            workspace_id=workspace_id,
            existing_state=existing_state,
            link_type=DocumentLinkType.INVOICE_TO_GR,
            invoice_id=invoice.id,
            target_goods_receipt_id=matched_grs[0].id if len(matched_grs) == 1 else None,
            external_reference=raw_ref,
            new_status=DocumentLinkStatus.MATCHED,
            method=method,
            candidates_json=[str(g.id) for g in matched_grs],
            reason=f"Matched {len(matched_grs)} Goods Receipt(s) via exact reference(s).",
        )

    def _link_payment_to_invoice(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        payment: Payment,
        method: DocumentLinkMethod,
    ) -> LinkEvaluationResult:
        existing_state = self.linking_repo.get_link_state_for_update(
            db,
            workspace_id=workspace_id,
            link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
            payment_id=payment.id,
        )
        if (
            existing_state is not None
            and existing_state.status
            in (DocumentLinkStatus.MATCHED, DocumentLinkStatus.MANUALLY_LINKED)
            and payment.invoice_id is not None
        ):
            return LinkEvaluationResult(
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                status=existing_state.status,
                history_recorded=False,
            )

        ref = normalize_reference(payment.invoice_number_ref)
        if not ref:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=payment.id,
                external_reference=None,
                new_status=DocumentLinkStatus.NOT_APPLICABLE,
                method=method,
                reason="Payment has no Invoice reference.",
            )

        all_candidates = self.linking_repo.get_invoice_candidates(
            db, workspace_id=workspace_id, invoice_number_ref=ref
        )
        if not all_candidates:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=payment.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=method,
                reason=f"No Invoice found in workspace for reference '{ref}'.",
            )

        same_vendor = [c for c in all_candidates if c.vendor_id == payment.vendor_id]
        if not same_vendor:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=payment.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(c.id) for c in all_candidates],
                reason=(
                    f"Invoice reference '{ref}' exists only under different vendor(s) in workspace."
                ),
            )

        if len(same_vendor) > 1:
            return self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing_state,
                link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
                payment_id=payment.id,
                external_reference=ref,
                new_status=DocumentLinkStatus.AMBIGUOUS,
                method=method,
                candidates_json=[str(c.id) for c in same_vendor],
                reason=(
                    f"Multiple Invoices ({len(same_vendor)}) for the same vendor matched '{ref}'."
                ),
            )

        inv = same_vendor[0]
        payment.invoice_id = inv.id
        return self._record_state_and_history(
            db,
            workspace_id=workspace_id,
            existing_state=existing_state,
            link_type=DocumentLinkType.PAYMENT_TO_INVOICE,
            payment_id=payment.id,
            target_invoice_id=inv.id,
            external_reference=ref,
            new_status=DocumentLinkStatus.MATCHED,
            method=method,
            reason=f"Matched Invoice '{inv.invoice_number}' by exact reference and vendor.",
        )

    def _link_gr_lines_to_po_lines(self, *, gr: GoodsReceipt, po: PurchaseOrder) -> None:
        po_lines_by_num = {line.line_number: line for line in po.lines}
        po_lines_by_item: dict[str, list[Any]] = {}
        for line in po.lines:
            if line.item_reference:
                po_lines_by_item.setdefault(line.item_reference.strip().casefold(), []).append(line)

        for gr_line in gr.lines:
            if gr_line.purchase_order_line_id is not None:
                continue
            if gr_line.po_line_number_ref is not None:
                target = po_lines_by_num.get(gr_line.po_line_number_ref)
                if target is not None:
                    gr_line.purchase_order_line_id = target.id
                continue
            if gr_line.item_reference:
                item_matches = po_lines_by_item.get(gr_line.item_reference.strip().casefold(), [])
                if len(item_matches) == 1:
                    gr_line.purchase_order_line_id = item_matches[0].id

    def _link_invoice_lines_to_po_lines(self, *, invoice: Invoice, po: PurchaseOrder) -> None:
        po_lines_by_num = {line.line_number: line for line in po.lines}
        for inv_line in invoice.lines:
            if inv_line.purchase_order_line_id is not None:
                continue
            if inv_line.po_line_number_ref is not None:
                target = po_lines_by_num.get(inv_line.po_line_number_ref)
                if target is not None:
                    inv_line.purchase_order_line_id = target.id

    def _record_state_and_history(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        existing_state: DocumentLinkState | None,
        link_type: DocumentLinkType,
        new_status: DocumentLinkStatus,
        method: DocumentLinkMethod,
        goods_receipt_id: uuid.UUID | None = None,
        invoice_id: uuid.UUID | None = None,
        payment_id: uuid.UUID | None = None,
        target_purchase_order_id: uuid.UUID | None = None,
        target_goods_receipt_id: uuid.UUID | None = None,
        target_invoice_id: uuid.UUID | None = None,
        external_reference: str | None = None,
        candidates_json: list[str] | None = None,
        reason: str | None = None,
    ) -> LinkEvaluationResult:
        if existing_state is None:
            try:
                with db.begin_nested():
                    state = DocumentLinkState(
                        workspace_id=workspace_id,
                        link_type=link_type,
                        goods_receipt_id=goods_receipt_id,
                        invoice_id=invoice_id,
                        payment_id=payment_id,
                        target_purchase_order_id=target_purchase_order_id,
                        target_goods_receipt_id=target_goods_receipt_id,
                        target_invoice_id=target_invoice_id,
                        external_reference=external_reference,
                        status=new_status,
                        candidate_ids_json=candidates_json,
                        mismatch_reason=reason,
                    )
                    db.add(state)
                    db.flush()
                    self.linking_repo.append_history(
                        db,
                        DocumentLinkHistory(
                            workspace_id=workspace_id,
                            link_type=link_type,
                            goods_receipt_id=goods_receipt_id,
                            invoice_id=invoice_id,
                            payment_id=payment_id,
                            target_purchase_order_id=target_purchase_order_id,
                            target_goods_receipt_id=target_goods_receipt_id,
                            target_invoice_id=target_invoice_id,
                            original_reference=external_reference,
                            previous_status=None,
                            new_status=new_status,
                            matching_method=method,
                            candidates_json=candidates_json,
                            reason=reason,
                        ),
                    )
                    return LinkEvaluationResult(
                        link_type=link_type,
                        status=new_status,
                        history_recorded=True,
                    )
            except IntegrityError:
                existing_state = self.linking_repo.get_link_state_for_update(
                    db,
                    workspace_id=workspace_id,
                    link_type=link_type,
                    goods_receipt_id=goods_receipt_id,
                    invoice_id=invoice_id,
                    payment_id=payment_id,
                )
                assert existing_state is not None

        unchanged = (
            existing_state.status == new_status
            and existing_state.target_purchase_order_id == target_purchase_order_id
            and existing_state.target_goods_receipt_id == target_goods_receipt_id
            and existing_state.target_invoice_id == target_invoice_id
            and existing_state.candidate_ids_json == candidates_json
            and existing_state.external_reference == external_reference
        )
        if unchanged:
            return LinkEvaluationResult(
                link_type=link_type,
                status=new_status,
                history_recorded=False,
            )

        prev_status = existing_state.status
        existing_state.status = new_status
        existing_state.target_purchase_order_id = target_purchase_order_id
        existing_state.target_goods_receipt_id = target_goods_receipt_id
        existing_state.target_invoice_id = target_invoice_id
        existing_state.external_reference = external_reference
        existing_state.candidate_ids_json = candidates_json
        existing_state.mismatch_reason = reason

        self.linking_repo.append_history(
            db,
            DocumentLinkHistory(
                workspace_id=workspace_id,
                link_type=link_type,
                goods_receipt_id=goods_receipt_id,
                invoice_id=invoice_id,
                payment_id=payment_id,
                target_purchase_order_id=target_purchase_order_id,
                target_goods_receipt_id=target_goods_receipt_id,
                target_invoice_id=target_invoice_id,
                original_reference=external_reference,
                previous_status=prev_status,
                new_status=new_status,
                matching_method=method,
                candidates_json=candidates_json,
                reason=reason,
            ),
        )
        return LinkEvaluationResult(
            link_type=link_type,
            status=new_status,
            history_recorded=True,
        )

    # ------------------------------------------------------------------
    # Manual Link & Unlink Operations (WP-06.4)
    # ------------------------------------------------------------------

    def manual_link(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        link_type: DocumentLinkType,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        reason: str,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> DocumentLinkState:
        """Manually link two workspace documents, enforcing vendor/PO consistency."""
        now = datetime.now(UTC)
        clean_reason = reason.strip()

        if link_type == DocumentLinkType.GR_TO_PO:
            gr = db.scalar(
                select(GoodsReceipt)
                .options(selectinload(GoodsReceipt.lines))
                .where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.id == source_document_id,
                )
                .with_for_update()
            )
            po = db.scalar(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.id == target_document_id,
                )
            )
            if gr is None or po is None:
                raise NotFoundException(
                    "Source or target document not found in workspace.",
                    code="TRANSACTION_NOT_FOUND",
                )
            if gr.vendor_id != po.vendor_id:
                raise BadRequestException(
                    "Cannot link Goods Receipt and Purchase Order from different vendors.",
                    code="VENDOR_MISMATCH",
                )
            existing = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                goods_receipt_id=gr.id,
            )
            if (
                existing is not None
                and existing.status == DocumentLinkStatus.MANUALLY_LINKED
                and existing.target_purchase_order_id != po.id
            ):
                raise ConflictException(
                    "Relationship is already manually linked; unlink first before re-linking.",
                    code="ALREADY_MANUALLY_LINKED",
                )
            gr.purchase_order_id = po.id
            self._link_gr_lines_to_po_lines(gr=gr, po=po)
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                goods_receipt_id=gr.id,
                target_purchase_order_id=po.id,
                external_reference=gr.po_number_ref,
                new_status=DocumentLinkStatus.MANUALLY_LINKED,
                method=DocumentLinkMethod.MANUAL,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                goods_receipt_id=gr.id,
            )
            assert state is not None
            state.resolved_by_user_id = actor.id
            state.resolved_at = now
            self._attach_actor_to_latest_history(db, workspace_id=workspace_id, actor_id=actor.id)

        elif link_type == DocumentLinkType.INVOICE_TO_PO:
            inv = db.scalar(
                select(Invoice)
                .options(selectinload(Invoice.lines))
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == source_document_id,
                )
                .with_for_update()
            )
            po = db.scalar(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.id == target_document_id,
                )
            )
            if inv is None or po is None:
                raise NotFoundException(
                    "Source or target document not found in workspace.",
                    code="TRANSACTION_NOT_FOUND",
                )
            if inv.vendor_id != po.vendor_id:
                raise BadRequestException(
                    "Cannot link Invoice and Purchase Order from different vendors.",
                    code="VENDOR_MISMATCH",
                )
            existing = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                invoice_id=inv.id,
            )
            if (
                existing is not None
                and existing.status == DocumentLinkStatus.MANUALLY_LINKED
                and existing.target_purchase_order_id != po.id
            ):
                raise ConflictException(
                    "Relationship is already manually linked; unlink first before re-linking.",
                    code="ALREADY_MANUALLY_LINKED",
                )
            inv.purchase_order_id = po.id
            self._link_invoice_lines_to_po_lines(invoice=inv, po=po)
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                invoice_id=inv.id,
                target_purchase_order_id=po.id,
                external_reference=inv.po_number_ref,
                new_status=DocumentLinkStatus.MANUALLY_LINKED,
                method=DocumentLinkMethod.MANUAL,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                invoice_id=inv.id,
            )
            assert state is not None
            state.resolved_by_user_id = actor.id
            state.resolved_at = now
            self._attach_actor_to_latest_history(db, workspace_id=workspace_id, actor_id=actor.id)

        elif link_type == DocumentLinkType.INVOICE_TO_GR:
            inv = db.scalar(
                select(Invoice)
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == source_document_id,
                )
                .with_for_update()
            )
            gr = db.scalar(
                select(GoodsReceipt).where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.id == target_document_id,
                )
            )
            if inv is None or gr is None:
                raise NotFoundException(
                    "Source or target document not found in workspace.",
                    code="TRANSACTION_NOT_FOUND",
                )
            if inv.vendor_id != gr.vendor_id:
                raise BadRequestException(
                    "Cannot link Invoice and Goods Receipt from different vendors.",
                    code="VENDOR_MISMATCH",
                )
            if (
                inv.purchase_order_id is not None
                and gr.purchase_order_id is not None
                and inv.purchase_order_id != gr.purchase_order_id
            ):
                raise BadRequestException(
                    "Cannot link Invoice and Goods Receipt referencing different Purchase Orders.",
                    code="PO_MISMATCH",
                )
            link_row = self.linking_repo.ensure_invoice_gr_link(
                db,
                workspace_id=workspace_id,
                invoice_id=inv.id,
                goods_receipt_id=gr.id,
                link_source=DocumentLinkSource.MANUAL,
                notes=clean_reason,
            )
            link_row.link_source = DocumentLinkSource.MANUAL
            link_row.linked_by_user_id = actor.id
            link_row.notes = clean_reason
            all_links = self.linking_repo.list_invoice_gr_links(
                db, workspace_id=workspace_id, invoice_id=inv.id
            )
            gr_ids = [str(item.goods_receipt_id) for item in all_links]
            existing = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                invoice_id=inv.id,
            )
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                invoice_id=inv.id,
                target_goods_receipt_id=all_links[0].goods_receipt_id
                if len(all_links) == 1
                else None,
                external_reference=inv.gr_number_ref,
                new_status=DocumentLinkStatus.MANUALLY_LINKED,
                method=DocumentLinkMethod.MANUAL,
                candidates_json=gr_ids,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                invoice_id=inv.id,
            )
            assert state is not None
            state.resolved_by_user_id = actor.id
            state.resolved_at = now
            self._attach_actor_to_latest_history(db, workspace_id=workspace_id, actor_id=actor.id)

        else:  # PAYMENT_TO_INVOICE
            pay = db.scalar(
                select(Payment)
                .where(
                    Payment.workspace_id == workspace_id,
                    Payment.id == source_document_id,
                )
                .with_for_update()
            )
            inv = db.scalar(
                select(Invoice).where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == target_document_id,
                )
            )
            if pay is None or inv is None:
                raise NotFoundException(
                    "Source or target document not found in workspace.",
                    code="TRANSACTION_NOT_FOUND",
                )
            if pay.vendor_id != inv.vendor_id:
                raise BadRequestException(
                    "Cannot link Payment and Invoice from different vendors.",
                    code="VENDOR_MISMATCH",
                )
            existing = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                payment_id=pay.id,
            )
            if (
                existing is not None
                and existing.status == DocumentLinkStatus.MANUALLY_LINKED
                and existing.target_invoice_id != inv.id
            ):
                raise ConflictException(
                    "Relationship is already manually linked; unlink first before re-linking.",
                    code="ALREADY_MANUALLY_LINKED",
                )
            pay.invoice_id = inv.id
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                payment_id=pay.id,
                target_invoice_id=inv.id,
                external_reference=pay.invoice_number_ref,
                new_status=DocumentLinkStatus.MANUALLY_LINKED,
                method=DocumentLinkMethod.MANUAL,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db,
                workspace_id=workspace_id,
                link_type=link_type,
                payment_id=pay.id,
            )
            assert state is not None
            state.resolved_by_user_id = actor.id
            state.resolved_at = now
            self._attach_actor_to_latest_history(db, workspace_id=workspace_id, actor_id=actor.id)

        self.audit_repo.record_event(
            db,
            event_type="transaction.manual_link_created",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type=link_type.value,
            target_id=str(source_document_id),
            metadata_json={
                "target_document_id": str(target_document_id),
                "reason": clean_reason,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(state)
        return state

    def manual_unlink(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        link_type: DocumentLinkType,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID | None,
        reason: str,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> DocumentLinkState:
        """Manually unlink an established relationship while preserving history."""
        now = datetime.now(UTC)
        clean_reason = reason.strip()

        if link_type == DocumentLinkType.GR_TO_PO:
            gr = db.scalar(
                select(GoodsReceipt)
                .options(selectinload(GoodsReceipt.lines))
                .where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.id == source_document_id,
                )
                .with_for_update()
            )
            if gr is None:
                raise NotFoundException("Goods Receipt not found.", code="TRANSACTION_NOT_FOUND")
            existing = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, goods_receipt_id=gr.id
            )
            gr.purchase_order_id = None
            for line in gr.lines:
                line.purchase_order_line_id = None
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                goods_receipt_id=gr.id,
                external_reference=gr.po_number_ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=DocumentLinkMethod.UNLINK,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, goods_receipt_id=gr.id
            )

        elif link_type == DocumentLinkType.INVOICE_TO_PO:
            inv = db.scalar(
                select(Invoice)
                .options(selectinload(Invoice.lines))
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == source_document_id,
                )
                .with_for_update()
            )
            if inv is None:
                raise NotFoundException("Invoice not found.", code="TRANSACTION_NOT_FOUND")
            existing = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, invoice_id=inv.id
            )
            inv.purchase_order_id = None
            for line in inv.lines:
                line.purchase_order_line_id = None
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                invoice_id=inv.id,
                external_reference=inv.po_number_ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=DocumentLinkMethod.UNLINK,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, invoice_id=inv.id
            )

        elif link_type == DocumentLinkType.INVOICE_TO_GR:
            inv = db.scalar(
                select(Invoice)
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == source_document_id,
                )
                .with_for_update()
            )
            if inv is None:
                raise NotFoundException("Invoice not found.", code="TRANSACTION_NOT_FOUND")
            del_stmt = delete(InvoiceGoodsReceiptLink).where(
                InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                InvoiceGoodsReceiptLink.invoice_id == inv.id,
            )
            if target_document_id is not None:
                del_stmt = del_stmt.where(
                    InvoiceGoodsReceiptLink.goods_receipt_id == target_document_id
                )
            res = db.execute(del_stmt)
            if target_document_id is not None and res.rowcount == 0:
                raise NotFoundException(
                    "Specified Invoice-to-Goods-Receipt link not found.",
                    code="LINK_NOT_FOUND",
                )
            db.flush()

            remaining = self.linking_repo.list_invoice_gr_links(
                db, workspace_id=workspace_id, invoice_id=inv.id
            )
            existing = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, invoice_id=inv.id
            )
            if remaining:
                self._record_state_and_history(
                    db,
                    workspace_id=workspace_id,
                    existing_state=existing,
                    link_type=link_type,
                    invoice_id=inv.id,
                    target_goods_receipt_id=remaining[0].goods_receipt_id
                    if len(remaining) == 1
                    else None,
                    external_reference=inv.gr_number_ref,
                    new_status=DocumentLinkStatus.MANUALLY_LINKED,
                    method=DocumentLinkMethod.UNLINK,
                    candidates_json=[str(x.goods_receipt_id) for x in remaining],
                    reason=clean_reason,
                )
            else:
                self._record_state_and_history(
                    db,
                    workspace_id=workspace_id,
                    existing_state=existing,
                    link_type=link_type,
                    invoice_id=inv.id,
                    external_reference=inv.gr_number_ref,
                    new_status=DocumentLinkStatus.UNMATCHED,
                    method=DocumentLinkMethod.UNLINK,
                    reason=clean_reason,
                )
            state = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, invoice_id=inv.id
            )

        else:  # PAYMENT_TO_INVOICE
            pay = db.scalar(
                select(Payment)
                .where(
                    Payment.workspace_id == workspace_id,
                    Payment.id == source_document_id,
                )
                .with_for_update()
            )
            if pay is None:
                raise NotFoundException("Payment not found.", code="TRANSACTION_NOT_FOUND")
            existing = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, payment_id=pay.id
            )
            pay.invoice_id = None
            self._record_state_and_history(
                db,
                workspace_id=workspace_id,
                existing_state=existing,
                link_type=link_type,
                payment_id=pay.id,
                external_reference=pay.invoice_number_ref,
                new_status=DocumentLinkStatus.UNMATCHED,
                method=DocumentLinkMethod.UNLINK,
                reason=clean_reason,
            )
            state = self.linking_repo.get_link_state_for_update(
                db, workspace_id=workspace_id, link_type=link_type, payment_id=pay.id
            )

        assert state is not None
        state.resolved_by_user_id = actor.id
        state.resolved_at = now
        self._attach_actor_to_latest_history(db, workspace_id=workspace_id, actor_id=actor.id)
        self.audit_repo.record_event(
            db,
            event_type="transaction.manual_unlink",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type=link_type.value,
            target_id=str(source_document_id),
            metadata_json={
                "target_document_id": str(target_document_id) if target_document_id else None,
                "reason": clean_reason,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(state)
        return state

    def _attach_actor_to_latest_history(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        actor_id: uuid.UUID,
    ) -> None:
        """Set actor_user_id on newly flushed pending DocumentLinkHistory instances in session."""
        for obj in db.new:
            if (
                isinstance(obj, DocumentLinkHistory)
                and obj.workspace_id == workspace_id
                and obj.actor_user_id is None
            ):
                obj.actor_user_id = actor_id
