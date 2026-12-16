"""SQLAlchemy ORM models for Purchase Orders, Goods Receipts, Invoices/Credit Notes, and Payments."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.financial_enums import (
    DocumentChangeType,
    FinancialDirection,
    FinancialDocumentType,
    InvoiceSubtype,
)
from app.models.imports import _str_enum


class PurchaseOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Workspace-scoped Purchase Order header with import provenance."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_purchase_orders_workspace_id_id"),
        UniqueConstraint("workspace_id", "po_number", name="uq_purchase_orders_workspace_po_number"),
        ForeignKeyConstraint(
            ["workspace_id", "vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "char_length(currency) = 3 AND currency = upper(currency)",
            name="valid_po_currency",
        ),
        CheckConstraint("total_amount >= 0", name="non_negative_po_total"),
        CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_po_tax",
        ),
        CheckConstraint("revision_number >= 1", name="positive_po_revision"),
        Index("ix_purchase_orders_workspace_order_date", "workspace_id", "order_date"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(128), nullable=False)
    vendor_code_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="open",
        server_default=text("'open'"),
    )
    revision_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        back_populates="purchase_order",
        cascade="all, delete-orphan",
    )


class PurchaseOrderLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item belonging to a Purchase Order with row-level import traceability."""

    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("purchase_order_id", "line_number"),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("line_number >= 1", name="positive_po_line_number"),
        CheckConstraint("quantity >= 0", name="non_negative_po_line_qty"),
        CheckConstraint("unit_price >= 0", name="non_negative_po_line_unit_price"),
        CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_po_line_tax",
        ),
        CheckConstraint("line_total >= 0", name="non_negative_po_line_total"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    item_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_of_measure: Mapped[str | None] = mapped_column(String(32), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="lines")


class GoodsReceipt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Workspace-scoped Goods Receipt header supporting partial and multiple deliveries."""

    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_goods_receipts_workspace_id_id"),
        UniqueConstraint("workspace_id", "gr_number", name="uq_goods_receipts_workspace_gr_number"),
        ForeignKeyConstraint(
            ["workspace_id", "vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("revision_number >= 1", name="positive_gr_revision"),
        Index("ix_goods_receipts_workspace_receipt_date", "workspace_id", "receipt_date"),
        Index("ix_goods_receipts_workspace_po_ref", "workspace_id", "po_number_ref"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    gr_number: Mapped[str] = mapped_column(String(128), nullable=False)
    po_number_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_code_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="received",
        server_default=text("'received'"),
    )
    revision_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )

    lines: Mapped[list["GoodsReceiptLine"]] = relationship(
        back_populates="goods_receipt",
        cascade="all, delete-orphan",
    )


class GoodsReceiptLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item belonging to a Goods Receipt with optional PO-line reference."""

    __tablename__ = "goods_receipt_lines"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("goods_receipt_id", "line_number"),
        ForeignKeyConstraint(
            ["workspace_id", "goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_line_id"],
            ["purchase_order_lines.workspace_id", "purchase_order_lines.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("line_number >= 1", name="positive_gr_line_number"),
        CheckConstraint("received_quantity >= 0", name="non_negative_gr_received_qty"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    purchase_order_line_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    po_line_number_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_of_measure: Mapped[str | None] = mapped_column(String(32), nullable=True)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)

    goods_receipt: Mapped["GoodsReceipt"] = relationship(back_populates="lines")


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Workspace-scoped Invoice or Credit Note header using positive amounts + direction."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_invoices_workspace_id_id"),
        UniqueConstraint(
            "workspace_id",
            "vendor_id",
            "invoice_number",
            "document_subtype",
            name="uq_invoices_workspace_vendor_num_subtype",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "document_subtype IN ('standard_invoice', 'credit_note')",
            name="valid_invoice_subtype",
        ),
        CheckConstraint(
            "financial_direction IN ('debit', 'credit')",
            name="valid_invoice_direction",
        ),
        CheckConstraint(
            "(document_subtype = 'standard_invoice' AND financial_direction = 'debit') OR "
            "(document_subtype = 'credit_note' AND financial_direction = 'credit')",
            name="consistent_invoice_subtype_direction",
        ),
        CheckConstraint(
            "char_length(currency) = 3 AND currency = upper(currency)",
            name="valid_invoice_currency",
        ),
        CheckConstraint(
            "subtotal_amount IS NULL OR subtotal_amount >= 0",
            name="non_negative_invoice_subtotal",
        ),
        CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_invoice_tax",
        ),
        CheckConstraint("total_amount >= 0", name="non_negative_invoice_total"),
        CheckConstraint("revision_number >= 1", name="positive_invoice_revision"),
        Index("ix_invoices_workspace_invoice_date", "workspace_id", "invoice_date"),
        Index("ix_invoices_workspace_po_ref", "workspace_id", "po_number_ref"),
        Index("ix_invoices_workspace_gr_ref", "workspace_id", "gr_number_ref"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    invoice_number: Mapped[str] = mapped_column(String(128), nullable=False)
    document_subtype: Mapped[InvoiceSubtype] = mapped_column(
        _str_enum(InvoiceSubtype),
        nullable=False,
        default=InvoiceSubtype.STANDARD_INVOICE,
        server_default=text("'standard_invoice'"),
    )
    financial_direction: Mapped[FinancialDirection] = mapped_column(
        _str_enum(FinancialDirection),
        nullable=False,
        default=FinancialDirection.DEBIT,
        server_default=text("'debit'"),
    )
    po_number_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    gr_number_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_code_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="open",
        server_default=text("'open'"),
    )
    revision_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )

    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
    )


class InvoiceLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item belonging to an Invoice or Credit Note."""

    __tablename__ = "invoice_lines"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("invoice_id", "line_number"),
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_line_id"],
            ["purchase_order_lines.workspace_id", "purchase_order_lines.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("line_number >= 1", name="positive_invoice_line_number"),
        CheckConstraint("quantity >= 0", name="non_negative_invoice_line_qty"),
        CheckConstraint("unit_price >= 0", name="non_negative_invoice_line_unit_price"),
        CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_invoice_line_tax",
        ),
        CheckConstraint("line_total >= 0", name="non_negative_invoice_line_total"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    purchase_order_line_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    po_line_number_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="lines")


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Document-level Payment record scoped to a workspace."""

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_payments_workspace_id_id"),
        UniqueConstraint("workspace_id", "payment_reference", name="uq_payments_workspace_payment_ref"),
        ForeignKeyConstraint(
            ["workspace_id", "vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "char_length(currency) = 3 AND currency = upper(currency)",
            name="valid_payment_currency",
        ),
        CheckConstraint("amount >= 0", name="non_negative_payment_amount"),
        CheckConstraint("revision_number >= 1", name="positive_payment_revision"),
        Index("ix_payments_workspace_payment_date", "workspace_id", "payment_date"),
        Index("ix_payments_workspace_invoice_ref", "workspace_id", "invoice_number_ref"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    payment_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    invoice_number_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_code_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="posted",
        server_default=text("'posted'"),
    )
    revision_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )


class FinancialDocumentRevision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable provenance & change-history log for financial document headers."""

    __tablename__ = "financial_document_revisions"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "document_type",
            "document_id",
            "revision_number",
            "import_record_id",
            name="uq_fin_doc_revisions_ws_doc_rev_record",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "document_type IN ('purchase_order', 'goods_receipt', 'invoice', 'payment')",
            name="valid_revision_document_type",
        ),
        CheckConstraint(
            "change_type IN ('created', 'line_added', 'confirmed_update')",
            name="valid_revision_change_type",
        ),
        CheckConstraint("revision_number >= 1", name="positive_doc_revision_number"),
        Index(
            "ix_fin_doc_revisions_ws_doc",
            "workspace_id",
            "document_type",
            "document_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_type: Mapped[FinancialDocumentType] = mapped_column(
        _str_enum(FinancialDocumentType),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    change_type: Mapped[DocumentChangeType] = mapped_column(
        _str_enum(DocumentChangeType),
        nullable=False,
    )
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
