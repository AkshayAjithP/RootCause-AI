"""Workspace-scoped repository for deterministic document linking and history (WP-06.3)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.financial import (
    GoodsReceipt,
    Invoice,
    Payment,
    PurchaseOrder,
)
from app.models.financial_enums import (
    DocumentLinkSource,
    DocumentLinkStatus,
    DocumentLinkType,
)
from app.models.transaction_linking import (
    DocumentLinkHistory,
    DocumentLinkState,
    InvoiceGoodsReceiptLink,
)


class DocumentLinkingRepository:
    """Encapsulates workspace-isolated queries, locks, and append-only link history."""

    def get_purchase_order_candidates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        po_number_ref: str,
    ) -> list[PurchaseOrder]:
        exact = list(
            db.scalars(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.po_number == po_number_ref,
                )
            ).all()
        )
        if exact:
            return exact

        norm = po_number_ref.strip().casefold()
        return list(
            db.scalars(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    func.lower(func.btrim(PurchaseOrder.po_number)) == norm,
                )
            ).all()
        )

    def get_goods_receipt_candidates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        gr_number_ref: str,
    ) -> list[GoodsReceipt]:
        exact = list(
            db.scalars(
                select(GoodsReceipt).where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.gr_number == gr_number_ref,
                )
            ).all()
        )
        if exact:
            return exact

        norm = gr_number_ref.strip().casefold()
        return list(
            db.scalars(
                select(GoodsReceipt).where(
                    GoodsReceipt.workspace_id == workspace_id,
                    func.lower(func.btrim(GoodsReceipt.gr_number)) == norm,
                )
            ).all()
        )

    def get_invoice_candidates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice_number_ref: str,
    ) -> list[Invoice]:
        exact = list(
            db.scalars(
                select(Invoice).where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.invoice_number == invoice_number_ref,
                )
            ).all()
        )
        if exact:
            return exact

        norm = invoice_number_ref.strip().casefold()
        return list(
            db.scalars(
                select(Invoice).where(
                    Invoice.workspace_id == workspace_id,
                    func.lower(func.btrim(Invoice.invoice_number)) == norm,
                )
            ).all()
        )

    def get_link_state_for_update(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        link_type: DocumentLinkType,
        goods_receipt_id: uuid.UUID | None = None,
        invoice_id: uuid.UUID | None = None,
        payment_id: uuid.UUID | None = None,
    ) -> DocumentLinkState | None:
        stmt = select(DocumentLinkState).where(
            DocumentLinkState.workspace_id == workspace_id,
            DocumentLinkState.link_type == link_type,
        )
        if goods_receipt_id is not None:
            stmt = stmt.where(DocumentLinkState.goods_receipt_id == goods_receipt_id)
        elif invoice_id is not None:
            stmt = stmt.where(DocumentLinkState.invoice_id == invoice_id)
        elif payment_id is not None:
            stmt = stmt.where(DocumentLinkState.payment_id == payment_id)
        return db.scalar(stmt.with_for_update())

    def ensure_invoice_gr_link(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice_id: uuid.UUID,
        goods_receipt_id: uuid.UUID,
        link_source: DocumentLinkSource = DocumentLinkSource.AUTO,
        notes: str | None = None,
    ) -> InvoiceGoodsReceiptLink:
        existing = db.scalar(
            select(InvoiceGoodsReceiptLink).where(
                InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                InvoiceGoodsReceiptLink.invoice_id == invoice_id,
                InvoiceGoodsReceiptLink.goods_receipt_id == goods_receipt_id,
            )
        )
        if existing is not None:
            return existing

        try:
            with db.begin_nested():
                row = InvoiceGoodsReceiptLink(
                    workspace_id=workspace_id,
                    invoice_id=invoice_id,
                    goods_receipt_id=goods_receipt_id,
                    link_source=link_source,
                    notes=notes,
                )
                db.add(row)
                db.flush()
                return row
        except IntegrityError:
            existing = db.scalar(
                select(InvoiceGoodsReceiptLink).where(
                    InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                    InvoiceGoodsReceiptLink.invoice_id == invoice_id,
                    InvoiceGoodsReceiptLink.goods_receipt_id == goods_receipt_id,
                )
            )
            assert existing is not None
            return existing

    def list_invoice_gr_links(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice_id: uuid.UUID,
    ) -> list[InvoiceGoodsReceiptLink]:
        return list(
            db.scalars(
                select(InvoiceGoodsReceiptLink).where(
                    InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                    InvoiceGoodsReceiptLink.invoice_id == invoice_id,
                )
            ).all()
        )

    def append_history(self, db: Session, entry: DocumentLinkHistory) -> None:
        """Append-only insert for relationship history (never update or delete)."""
        db.add(entry)

    def list_unresolved_grs_for_po_ref(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        po_number: str,
    ) -> list[GoodsReceipt]:
        norm = po_number.strip().casefold()
        return list(
            db.scalars(
                select(GoodsReceipt)
                .options(selectinload(GoodsReceipt.lines))
                .where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.purchase_order_id.is_(None),
                    GoodsReceipt.po_number_ref.is_not(None),
                    func.lower(func.btrim(GoodsReceipt.po_number_ref)) == norm,
                )
                .with_for_update()
            ).all()
        )

    def list_unresolved_invoices_for_po_ref(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        po_number: str,
    ) -> list[Invoice]:
        norm = po_number.strip().casefold()
        return list(
            db.scalars(
                select(Invoice)
                .options(selectinload(Invoice.lines))
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.purchase_order_id.is_(None),
                    Invoice.po_number_ref.is_not(None),
                    func.lower(func.btrim(Invoice.po_number_ref)) == norm,
                )
                .with_for_update()
            ).all()
        )

    def list_unresolved_invoices_for_gr_backlink(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
    ) -> list[Invoice]:
        unresolved_states = (
            select(DocumentLinkState.invoice_id)
            .where(
                DocumentLinkState.workspace_id == workspace_id,
                DocumentLinkState.link_type == DocumentLinkType.INVOICE_TO_GR,
                DocumentLinkState.status.in_(
                    (DocumentLinkStatus.UNMATCHED, DocumentLinkStatus.AMBIGUOUS)
                ),
                DocumentLinkState.invoice_id.is_not(None),
            )
        )
        return list(
            db.scalars(
                select(Invoice)
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.gr_number_ref.is_not(None),
                    Invoice.id.in_(unresolved_states),
                )
                .with_for_update()
            ).all()
        )

    def list_unresolved_payments_for_invoice_ref(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invoice_number: str,
    ) -> list[Payment]:
        norm = invoice_number.strip().casefold()
        return list(
            db.scalars(
                select(Payment)
                .where(
                    Payment.workspace_id == workspace_id,
                    Payment.invoice_id.is_(None),
                    Payment.invoice_number_ref.is_not(None),
                    func.lower(func.btrim(Payment.invoice_number_ref)) == norm,
                )
                .with_for_update()
            ).all()
        )
