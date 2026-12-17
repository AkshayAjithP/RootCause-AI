"""Workspace-scoped query service for financial transactions, vendors, and links (WP-06.4)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.models.financial import (
    FinancialDocumentRevision,
    GoodsReceipt,
    Invoice,
    Payment,
    PurchaseOrder,
)
from app.models.financial_enums import (
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
)
from app.models.imports import ImportFile, ImportRecord, Vendor, VendorAlias
from app.models.transaction_linking import (
    DocumentLinkHistory,
    DocumentLinkState,
    InvoiceGoodsReceiptLink,
)
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.schemas.transactions import (
    DocumentLinkHistoryResponse,
    DocumentLinkStateResponse,
    InvoiceGrLinkItemResponse,
    PaginatedLinkHistoryResponse,
    PaginatedLinkStatesResponse,
    PaginatedTransactionsResponse,
    PaginatedVendorsResponse,
    TransactionDetailResponse,
    TransactionLineResponse,
    TransactionProvenanceResponse,
    TransactionRevisionResponse,
    TransactionSummaryResponse,
    VendorAliasResponse,
    VendorDetailResponse,
    VendorSummaryResponse,
)
from app.services.vendor_resolution_service import normalize_vendor_name


def _serialize_vendor(v: Vendor) -> VendorSummaryResponse:
    return VendorSummaryResponse(
        id=v.id,
        workspace_id=v.workspace_id,
        vendor_code=v.vendor_code,
        canonical_name=v.canonical_name,
        normalized_name=v.normalized_name,
        tax_id=v.tax_id,
        is_active=v.is_active,
        created_at=v.created_at,
    )


def _serialize_link_state(s: DocumentLinkState) -> DocumentLinkStateResponse:
    cands = s.candidate_ids_json if isinstance(s.candidate_ids_json, list) else []
    return DocumentLinkStateResponse(
        id=s.id,
        workspace_id=s.workspace_id,
        link_type=s.link_type,
        goods_receipt_id=s.goods_receipt_id,
        invoice_id=s.invoice_id,
        payment_id=s.payment_id,
        target_purchase_order_id=s.target_purchase_order_id,
        target_goods_receipt_id=s.target_goods_receipt_id,
        target_invoice_id=s.target_invoice_id,
        external_reference=s.external_reference,
        status=s.status,
        candidate_ids=[str(c) for c in cands],
        mismatch_reason=s.mismatch_reason,
        resolved_by_user_id=s.resolved_by_user_id,
        resolved_at=s.resolved_at,
        updated_at=s.updated_at,
    )


def _serialize_link_history(h: DocumentLinkHistory) -> DocumentLinkHistoryResponse:
    cands = h.candidates_json if isinstance(h.candidates_json, list) else []
    return DocumentLinkHistoryResponse(
        id=h.id,
        workspace_id=h.workspace_id,
        link_type=h.link_type,
        goods_receipt_id=h.goods_receipt_id,
        invoice_id=h.invoice_id,
        payment_id=h.payment_id,
        target_purchase_order_id=h.target_purchase_order_id,
        target_goods_receipt_id=h.target_goods_receipt_id,
        target_invoice_id=h.target_invoice_id,
        original_reference=h.original_reference,
        previous_status=h.previous_status,
        new_status=h.new_status,
        matching_method=h.matching_method,
        candidates=[str(c) for c in cands],
        reason=h.reason,
        actor_user_id=h.actor_user_id,
        created_at=h.created_at,
    )


class TransactionQueryService:
    """Provides workspace-isolated reads for transactions, vendors, and link queues."""

    def __init__(self, *, audit_repo: AuditRepository | None = None) -> None:
        self.audit_repo = audit_repo or AuditRepository()

    def list_transactions(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType | None = None,
        vendor_id: uuid.UUID | None = None,
        search: str | None = None,
        status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedTransactionsResponse:
        """List workspace financial documents with deterministic sorting and pagination."""
        doc_types = (
            [document_type]
            if document_type is not None
            else [
                FinancialDocumentType.PURCHASE_ORDER,
                FinancialDocumentType.GOODS_RECEIPT,
                FinancialDocumentType.INVOICE,
                FinancialDocumentType.PAYMENT,
            ]
        )
        search_norm = search.strip().casefold() if search and search.strip() else None
        status_norm = status.strip().casefold() if status and status.strip() else None

        vendors_by_id = {
            v.id: v
            for v in db.scalars(
                select(Vendor).where(Vendor.workspace_id == workspace_id)
            ).all()
        }

        collected: list[TransactionSummaryResponse] = []

        if FinancialDocumentType.PURCHASE_ORDER in doc_types:
            stmt = select(PurchaseOrder).where(PurchaseOrder.workspace_id == workspace_id)
            if vendor_id is not None:
                stmt = stmt.where(PurchaseOrder.vendor_id == vendor_id)
            if date_from is not None:
                stmt = stmt.where(PurchaseOrder.order_date >= date_from)
            if date_to is not None:
                stmt = stmt.where(PurchaseOrder.order_date <= date_to)
            for po in db.scalars(stmt).all():
                if status_norm and po.status.strip().casefold() != status_norm:
                    continue
                if search_norm and search_norm not in po.po_number.casefold():
                    continue
                v = vendors_by_id.get(po.vendor_id)
                collected.append(
                    TransactionSummaryResponse(
                        id=po.id,
                        workspace_id=po.workspace_id,
                        document_type=FinancialDocumentType.PURCHASE_ORDER,
                        document_number=po.po_number,
                        vendor_id=po.vendor_id,
                        vendor_name=v.canonical_name if v else po.vendor_name_raw,
                        vendor_code=v.vendor_code if v else po.vendor_code_raw,
                        currency=po.currency,
                        amount=po.total_amount,
                        document_date=po.order_date,
                        status=po.status,
                        revision_number=po.revision_number,
                        created_at=po.created_at,
                    )
                )

        if FinancialDocumentType.GOODS_RECEIPT in doc_types:
            stmt_gr = select(GoodsReceipt).where(GoodsReceipt.workspace_id == workspace_id)
            if vendor_id is not None:
                stmt_gr = stmt_gr.where(GoodsReceipt.vendor_id == vendor_id)
            if date_from is not None:
                stmt_gr = stmt_gr.where(GoodsReceipt.receipt_date >= date_from)
            if date_to is not None:
                stmt_gr = stmt_gr.where(GoodsReceipt.receipt_date <= date_to)
            for gr in db.scalars(stmt_gr).all():
                if status_norm and gr.status.strip().casefold() != status_norm:
                    continue
                if search_norm and (
                    search_norm not in gr.gr_number.casefold()
                    and search_norm not in (gr.po_number_ref or "").casefold()
                ):
                    continue
                v = vendors_by_id.get(gr.vendor_id)
                collected.append(
                    TransactionSummaryResponse(
                        id=gr.id,
                        workspace_id=gr.workspace_id,
                        document_type=FinancialDocumentType.GOODS_RECEIPT,
                        document_number=gr.gr_number,
                        vendor_id=gr.vendor_id,
                        vendor_name=v.canonical_name if v else gr.vendor_name_raw,
                        vendor_code=v.vendor_code if v else gr.vendor_code_raw,
                        currency=None,
                        amount=None,
                        document_date=gr.receipt_date,
                        status=gr.status,
                        revision_number=gr.revision_number,
                        reference_po=gr.po_number_ref,
                        created_at=gr.created_at,
                    )
                )

        if FinancialDocumentType.INVOICE in doc_types:
            stmt_inv = select(Invoice).where(Invoice.workspace_id == workspace_id)
            if vendor_id is not None:
                stmt_inv = stmt_inv.where(Invoice.vendor_id == vendor_id)
            if date_from is not None:
                stmt_inv = stmt_inv.where(Invoice.invoice_date >= date_from)
            if date_to is not None:
                stmt_inv = stmt_inv.where(Invoice.invoice_date <= date_to)
            for inv in db.scalars(stmt_inv).all():
                if status_norm and inv.status.strip().casefold() != status_norm:
                    continue
                if search_norm and (
                    search_norm not in inv.invoice_number.casefold()
                    and search_norm not in (inv.po_number_ref or "").casefold()
                    and search_norm not in (inv.gr_number_ref or "").casefold()
                ):
                    continue
                v = vendors_by_id.get(inv.vendor_id)
                collected.append(
                    TransactionSummaryResponse(
                        id=inv.id,
                        workspace_id=inv.workspace_id,
                        document_type=FinancialDocumentType.INVOICE,
                        document_number=inv.invoice_number,
                        vendor_id=inv.vendor_id,
                        vendor_name=v.canonical_name if v else inv.vendor_name_raw,
                        vendor_code=v.vendor_code if v else inv.vendor_code_raw,
                        currency=inv.currency,
                        amount=inv.total_amount,
                        document_date=inv.invoice_date,
                        status=inv.status,
                        revision_number=inv.revision_number,
                        document_subtype=inv.document_subtype,
                        financial_direction=inv.financial_direction,
                        reference_po=inv.po_number_ref,
                        reference_gr=inv.gr_number_ref,
                        created_at=inv.created_at,
                    )
                )

        if FinancialDocumentType.PAYMENT in doc_types:
            stmt_pay = select(Payment).where(Payment.workspace_id == workspace_id)
            if vendor_id is not None:
                stmt_pay = stmt_pay.where(Payment.vendor_id == vendor_id)
            if date_from is not None:
                stmt_pay = stmt_pay.where(Payment.payment_date >= date_from)
            if date_to is not None:
                stmt_pay = stmt_pay.where(Payment.payment_date <= date_to)
            for pay in db.scalars(stmt_pay).all():
                if status_norm and pay.status.strip().casefold() != status_norm:
                    continue
                if search_norm and (
                    search_norm not in pay.payment_reference.casefold()
                    and search_norm not in (pay.invoice_number_ref or "").casefold()
                ):
                    continue
                v = vendors_by_id.get(pay.vendor_id)
                collected.append(
                    TransactionSummaryResponse(
                        id=pay.id,
                        workspace_id=pay.workspace_id,
                        document_type=FinancialDocumentType.PAYMENT,
                        document_number=pay.payment_reference,
                        vendor_id=pay.vendor_id,
                        vendor_name=v.canonical_name if v else pay.vendor_name_raw,
                        vendor_code=v.vendor_code if v else pay.vendor_code_raw,
                        currency=pay.currency,
                        amount=pay.amount,
                        document_date=pay.payment_date,
                        status=pay.status,
                        revision_number=pay.revision_number,
                        reference_invoice=pay.invoice_number_ref,
                        created_at=pay.created_at,
                    )
                )

        collected.sort(
            key=lambda item: (item.document_date, item.created_at, str(item.id)),
            reverse=True,
        )
        total = len(collected)
        return PaginatedTransactionsResponse(
            items=collected[offset : offset + limit],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_transaction_detail(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        document_id: uuid.UUID,
    ) -> TransactionDetailResponse:
        """Fetch full document detail, lines, link states/history, revisions, and provenance."""
        doc: PurchaseOrder | GoodsReceipt | Invoice | Payment | None = None
        lines: list[TransactionLineResponse] = []
        header_details: dict[str, Any] = {}
        inv_gr_links: list[InvoiceGrLinkItemResponse] = []

        if document_type == FinancialDocumentType.PURCHASE_ORDER:
            doc = db.scalar(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.id == document_id,
                )
            )
            if doc is not None:
                header_details = {
                    "po_number": doc.po_number,
                    "currency": doc.currency,
                    "total_amount": str(doc.total_amount),
                    "tax_amount": str(doc.tax_amount) if doc.tax_amount is not None else None,
                    "order_date": doc.order_date.isoformat(),
                    "expected_delivery_date": (
                        doc.expected_delivery_date.isoformat()
                        if doc.expected_delivery_date is not None
                        else None
                    ),
                    "vendor_code_raw": doc.vendor_code_raw,
                    "vendor_name_raw": doc.vendor_name_raw,
                }
                lines = [
                    TransactionLineResponse(
                        id=line.id,
                        line_number=line.line_number,
                        item_reference=line.item_reference,
                        description=line.description,
                        quantity=line.quantity,
                        unit_of_measure=line.unit_of_measure,
                        unit_price=line.unit_price,
                        tax_amount=line.tax_amount,
                        line_total=line.line_total,
                    )
                    for line in sorted(doc.lines, key=lambda x: x.line_number)
                ]
        elif document_type == FinancialDocumentType.GOODS_RECEIPT:
            doc = db.scalar(
                select(GoodsReceipt)
                .options(selectinload(GoodsReceipt.lines))
                .where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.id == document_id,
                )
            )
            if doc is not None:
                header_details = {
                    "gr_number": doc.gr_number,
                    "po_number_ref": doc.po_number_ref,
                    "purchase_order_id": str(doc.purchase_order_id) if doc.purchase_order_id else None,
                    "receipt_date": doc.receipt_date.isoformat(),
                    "vendor_code_raw": doc.vendor_code_raw,
                    "vendor_name_raw": doc.vendor_name_raw,
                }
                lines = [
                    TransactionLineResponse(
                        id=line.id,
                        line_number=line.line_number,
                        item_reference=line.item_reference,
                        quantity=line.received_quantity,
                        unit_of_measure=line.unit_of_measure,
                        po_line_number_ref=line.po_line_number_ref,
                        purchase_order_line_id=line.purchase_order_line_id,
                        receipt_date=line.receipt_date,
                    )
                    for line in sorted(doc.lines, key=lambda x: x.line_number)
                ]
        elif document_type == FinancialDocumentType.INVOICE:
            doc = db.scalar(
                select(Invoice)
                .options(selectinload(Invoice.lines))
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == document_id,
                )
            )
            if doc is not None:
                header_details = {
                    "invoice_number": doc.invoice_number,
                    "document_subtype": doc.document_subtype.value,
                    "financial_direction": doc.financial_direction.value,
                    "po_number_ref": doc.po_number_ref,
                    "gr_number_ref": doc.gr_number_ref,
                    "purchase_order_id": str(doc.purchase_order_id) if doc.purchase_order_id else None,
                    "currency": doc.currency,
                    "subtotal_amount": (
                        str(doc.subtotal_amount) if doc.subtotal_amount is not None else None
                    ),
                    "tax_amount": str(doc.tax_amount) if doc.tax_amount is not None else None,
                    "total_amount": str(doc.total_amount),
                    "invoice_date": doc.invoice_date.isoformat(),
                    "due_date": doc.due_date.isoformat() if doc.due_date is not None else None,
                    "vendor_code_raw": doc.vendor_code_raw,
                    "vendor_name_raw": doc.vendor_name_raw,
                }
                lines = [
                    TransactionLineResponse(
                        id=line.id,
                        line_number=line.line_number,
                        description=line.description,
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                        tax_amount=line.tax_amount,
                        line_total=line.line_total,
                        po_line_number_ref=line.po_line_number_ref,
                        purchase_order_line_id=line.purchase_order_line_id,
                    )
                    for line in sorted(doc.lines, key=lambda x: x.line_number)
                ]
                inv_gr_links = [
                    InvoiceGrLinkItemResponse(
                        id=link.id,
                        invoice_id=link.invoice_id,
                        goods_receipt_id=link.goods_receipt_id,
                        link_source=link.link_source,
                        linked_by_user_id=link.linked_by_user_id,
                        linked_at=link.linked_at,
                        notes=link.notes,
                    )
                    for link in db.scalars(
                        select(InvoiceGoodsReceiptLink).where(
                            InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                            InvoiceGoodsReceiptLink.invoice_id == doc.id,
                        )
                    ).all()
                ]
        elif document_type == FinancialDocumentType.PAYMENT:
            doc = db.scalar(
                select(Payment).where(
                    Payment.workspace_id == workspace_id,
                    Payment.id == document_id,
                )
            )
            if doc is not None:
                header_details = {
                    "payment_reference": doc.payment_reference,
                    "invoice_number_ref": doc.invoice_number_ref,
                    "invoice_id": str(doc.invoice_id) if doc.invoice_id else None,
                    "currency": doc.currency,
                    "amount": str(doc.amount),
                    "payment_date": doc.payment_date.isoformat(),
                    "payment_method": doc.payment_method,
                    "vendor_code_raw": doc.vendor_code_raw,
                    "vendor_name_raw": doc.vendor_name_raw,
                }

        if doc is None:
            raise NotFoundException("Financial transaction not found.", code="TRANSACTION_NOT_FOUND")

        vendor = db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.id == doc.vendor_id,
            )
        )
        summary = self._build_summary(document_type=document_type, doc=doc, vendor=vendor)

        revs = list(
            db.scalars(
                select(FinancialDocumentRevision)
                .where(
                    FinancialDocumentRevision.workspace_id == workspace_id,
                    FinancialDocumentRevision.document_type == document_type,
                    FinancialDocumentRevision.document_id == doc.id,
                )
                .order_by(
                    FinancialDocumentRevision.revision_number.asc(),
                    FinancialDocumentRevision.created_at.asc(),
                )
            ).all()
        )
        rev_responses = [
            TransactionRevisionResponse(
                id=r.id,
                revision_number=r.revision_number,
                change_type=r.change_type,
                import_batch_id=r.import_batch_id,
                import_record_id=r.import_record_id,
                confirmed_by_user_id=r.confirmed_by_user_id,
                confirmed_at=r.confirmed_at,
                created_at=r.created_at,
            )
            for r in revs
        ]

        record_ids = list(dict.fromkeys([doc.import_record_id] + [r.import_record_id for r in revs]))
        provenance: list[TransactionProvenanceResponse] = []
        if record_ids:
            rows = db.execute(
                select(ImportRecord, ImportFile.original_filename)
                .join(
                    ImportFile,
                    (ImportFile.workspace_id == ImportRecord.workspace_id)
                    & (ImportFile.id == ImportRecord.import_file_id),
                )
                .where(
                    ImportRecord.workspace_id == workspace_id,
                    ImportRecord.id.in_(record_ids),
                )
                .order_by(ImportRecord.row_number.asc())
            ).all()
            provenance = [
                TransactionProvenanceResponse(
                    import_record_id=rec.id,
                    import_batch_id=rec.import_batch_id,
                    import_file_id=rec.import_file_id,
                    original_filename=fname,
                    row_number=rec.row_number,
                    status=rec.status,
                )
                for rec, fname in rows
            ]

        link_states: list[DocumentLinkStateResponse] = []
        link_history: list[DocumentLinkHistoryResponse] = []
        if document_type in (
            FinancialDocumentType.GOODS_RECEIPT,
            FinancialDocumentType.INVOICE,
            FinancialDocumentType.PAYMENT,
        ):
            state_stmt = select(DocumentLinkState).where(
                DocumentLinkState.workspace_id == workspace_id
            )
            hist_stmt = select(DocumentLinkHistory).where(
                DocumentLinkHistory.workspace_id == workspace_id
            )
            if document_type == FinancialDocumentType.GOODS_RECEIPT:
                state_stmt = state_stmt.where(DocumentLinkState.goods_receipt_id == doc.id)
                hist_stmt = hist_stmt.where(DocumentLinkHistory.goods_receipt_id == doc.id)
            elif document_type == FinancialDocumentType.INVOICE:
                state_stmt = state_stmt.where(DocumentLinkState.invoice_id == doc.id)
                hist_stmt = hist_stmt.where(DocumentLinkHistory.invoice_id == doc.id)
            else:
                state_stmt = state_stmt.where(DocumentLinkState.payment_id == doc.id)
                hist_stmt = hist_stmt.where(DocumentLinkHistory.payment_id == doc.id)

            link_states = [_serialize_link_state(s) for s in db.scalars(state_stmt).all()]
            link_history = [
                _serialize_link_history(h)
                for h in db.scalars(
                    hist_stmt.order_by(DocumentLinkHistory.created_at.asc())
                ).all()
            ]

        return TransactionDetailResponse(
            document=summary,
            header_details=header_details,
            lines=lines,
            link_states=link_states,
            invoice_gr_links=inv_gr_links,
            link_history=link_history,
            revisions=rev_responses,
            provenance=provenance,
        )

    def _build_summary(
        self,
        *,
        document_type: FinancialDocumentType,
        doc: PurchaseOrder | GoodsReceipt | Invoice | Payment,
        vendor: Vendor | None,
    ) -> TransactionSummaryResponse:
        if isinstance(doc, PurchaseOrder):
            return TransactionSummaryResponse(
                id=doc.id,
                workspace_id=doc.workspace_id,
                document_type=document_type,
                document_number=doc.po_number,
                vendor_id=doc.vendor_id,
                vendor_name=vendor.canonical_name if vendor else doc.vendor_name_raw,
                vendor_code=vendor.vendor_code if vendor else doc.vendor_code_raw,
                currency=doc.currency,
                amount=doc.total_amount,
                document_date=doc.order_date,
                status=doc.status,
                revision_number=doc.revision_number,
                created_at=doc.created_at,
            )
        if isinstance(doc, GoodsReceipt):
            return TransactionSummaryResponse(
                id=doc.id,
                workspace_id=doc.workspace_id,
                document_type=document_type,
                document_number=doc.gr_number,
                vendor_id=doc.vendor_id,
                vendor_name=vendor.canonical_name if vendor else doc.vendor_name_raw,
                vendor_code=vendor.vendor_code if vendor else doc.vendor_code_raw,
                currency=None,
                amount=None,
                document_date=doc.receipt_date,
                status=doc.status,
                revision_number=doc.revision_number,
                reference_po=doc.po_number_ref,
                created_at=doc.created_at,
            )
        if isinstance(doc, Invoice):
            return TransactionSummaryResponse(
                id=doc.id,
                workspace_id=doc.workspace_id,
                document_type=document_type,
                document_number=doc.invoice_number,
                vendor_id=doc.vendor_id,
                vendor_name=vendor.canonical_name if vendor else doc.vendor_name_raw,
                vendor_code=vendor.vendor_code if vendor else doc.vendor_code_raw,
                currency=doc.currency,
                amount=doc.total_amount,
                document_date=doc.invoice_date,
                status=doc.status,
                revision_number=doc.revision_number,
                document_subtype=doc.document_subtype,
                financial_direction=doc.financial_direction,
                reference_po=doc.po_number_ref,
                reference_gr=doc.gr_number_ref,
                created_at=doc.created_at,
            )
        assert isinstance(doc, Payment)
        return TransactionSummaryResponse(
            id=doc.id,
            workspace_id=doc.workspace_id,
            document_type=document_type,
            document_number=doc.payment_reference,
            vendor_id=doc.vendor_id,
            vendor_name=vendor.canonical_name if vendor else doc.vendor_name_raw,
            vendor_code=vendor.vendor_code if vendor else doc.vendor_code_raw,
            currency=doc.currency,
            amount=doc.amount,
            document_date=doc.payment_date,
            status=doc.status,
            revision_number=doc.revision_number,
            reference_invoice=doc.invoice_number_ref,
            created_at=doc.created_at,
        )

    def list_link_states(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        status: DocumentLinkStatus | None = None,
        link_type: DocumentLinkType | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedLinkStatesResponse:
        base = select(DocumentLinkState).where(DocumentLinkState.workspace_id == workspace_id)
        if status is not None:
            base = base.where(DocumentLinkState.status == status)
        if link_type is not None:
            base = base.where(DocumentLinkState.link_type == link_type)
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            db.scalars(
                base.order_by(DocumentLinkState.updated_at.desc(), DocumentLinkState.id.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedLinkStatesResponse(
            items=[_serialize_link_state(s) for s in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_link_history(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        link_type: DocumentLinkType | None = None,
        source_document_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedLinkHistoryResponse:
        base = select(DocumentLinkHistory).where(
            DocumentLinkHistory.workspace_id == workspace_id
        )
        if link_type is not None:
            base = base.where(DocumentLinkHistory.link_type == link_type)
        if source_document_id is not None:
            base = base.where(
                (DocumentLinkHistory.goods_receipt_id == source_document_id)
                | (DocumentLinkHistory.invoice_id == source_document_id)
                | (DocumentLinkHistory.payment_id == source_document_id)
            )
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            db.scalars(
                base.order_by(DocumentLinkHistory.created_at.desc(), DocumentLinkHistory.id.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedLinkHistoryResponse(
            items=[_serialize_link_history(h) for h in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_vendors(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedVendorsResponse:
        base = select(Vendor).where(Vendor.workspace_id == workspace_id)
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            base = base.where(
                Vendor.canonical_name.ilike(pattern) | Vendor.vendor_code.ilike(pattern)
            )
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            db.scalars(
                base.order_by(Vendor.canonical_name.asc(), Vendor.id.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedVendorsResponse(
            items=[_serialize_vendor(v) for v in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_vendor_detail(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_id: uuid.UUID,
    ) -> VendorDetailResponse:
        vendor = db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.id == vendor_id,
            )
        )
        if vendor is None:
            raise NotFoundException("Vendor not found.", code="VENDOR_NOT_FOUND")
        aliases = list(
            db.scalars(
                select(VendorAlias)
                .where(
                    VendorAlias.workspace_id == workspace_id,
                    VendorAlias.vendor_id == vendor.id,
                )
                .order_by(VendorAlias.created_at.asc())
            ).all()
        )
        return VendorDetailResponse(
            **_serialize_vendor(vendor).model_dump(),
            aliases=[
                VendorAliasResponse(
                    id=a.id,
                    vendor_id=a.vendor_id,
                    alias_name=a.alias_name,
                    normalized_alias=a.normalized_alias,
                    created_by_user_id=a.created_by_user_id,
                    created_at=a.created_at,
                )
                for a in aliases
            ],
        )

    def create_vendor_alias(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_id: uuid.UUID,
        alias_name: str,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> VendorAliasResponse:
        vendor = db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.id == vendor_id,
            )
        )
        if vendor is None:
            raise NotFoundException("Vendor not found.", code="VENDOR_NOT_FOUND")

        cleaned = alias_name.strip()
        norm = normalize_vendor_name(cleaned)
        if not cleaned or not norm:
            raise BadRequestException("Alias name cannot be empty.", code="INVALID_VENDOR_ALIAS")

        alias = VendorAlias(
            workspace_id=workspace_id,
            vendor_id=vendor.id,
            alias_name=cleaned,
            normalized_alias=norm,
            created_by_user_id=actor.id,
        )
        try:
            db.add(alias)
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictException(
                "Vendor alias already exists in this workspace.",
                code="VENDOR_ALIAS_EXISTS",
            ) from exc

        self.audit_repo.record_event(
            db,
            event_type="vendor.alias_created",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="vendor",
            target_id=str(vendor.id),
            metadata_json={"alias_id": str(alias.id), "alias_name": cleaned},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        return VendorAliasResponse(
            id=alias.id,
            vendor_id=alias.vendor_id,
            alias_name=alias.alias_name,
            normalized_alias=alias.normalized_alias,
            created_by_user_id=alias.created_by_user_id,
            created_at=alias.created_at,
        )
