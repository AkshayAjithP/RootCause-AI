"""SQLAlchemy ORM models for WP-06 document linking, link history, and change sets."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.financial_enums import (
    ChangeSetStatus,
    DocumentLinkMethod,
    DocumentLinkSource,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
)

if TYPE_CHECKING:
    from app.models.financial import GoodsReceipt, Invoice, Payment, PurchaseOrder
    from app.models.imports import ImportRecord
    from app.models.user import User


def _str_enum(enum_cls: type, length: int = 32) -> SAEnum:
    return SAEnum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda cls: [member.value for member in cls],
        length=length,
    )


class InvoiceGoodsReceiptLink(UUIDPrimaryKeyMixin, Base):
    """Workspace-scoped many-to-many link between Invoices and Goods Receipts."""

    __tablename__ = "invoice_goods_receipt_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id",
            "invoice_id",
            "goods_receipt_id",
            name="uq_inv_gr_links_ws_inv_gr",
        ),
        CheckConstraint(
            "link_source IN ('auto', 'manual')",
            name="valid_inv_gr_link_source",
        ),
        Index(
            "ix_inv_gr_links_ws_gr",
            "workspace_id",
            "goods_receipt_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    link_source: Mapped[DocumentLinkSource] = mapped_column(
        _str_enum(DocumentLinkSource, length=16),
        nullable=False,
    )
    linked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    invoice: Mapped["Invoice"] = relationship()
    goods_receipt: Mapped["GoodsReceipt"] = relationship(overlaps="invoice")
    linked_by: Mapped["User | None"] = relationship()


class DocumentLinkState(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Current relationship resolution state for typed financial document links."""

    __tablename__ = "document_link_states"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_src_gr",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_src_inv",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "payment_id"],
            ["payments.workspace_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_src_pay",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_tgt_po",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_tgt_gr",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_states_tgt_inv",
        ),
        CheckConstraint(
            "link_type IN ('gr_to_po', 'invoice_to_po', 'invoice_to_gr', 'payment_to_invoice')",
            name="valid_doc_link_state_type",
        ),
        CheckConstraint(
            "status IN ('unmatched', 'ambiguous', 'matched', 'manually_linked', 'not_applicable')",
            name="valid_doc_link_state_status",
        ),
        CheckConstraint(
            "("
            "(link_type = 'gr_to_po' AND goods_receipt_id IS NOT NULL AND invoice_id IS NULL AND payment_id IS NULL) OR "
            "(link_type IN ('invoice_to_po', 'invoice_to_gr') AND invoice_id IS NOT NULL AND goods_receipt_id IS NULL AND payment_id IS NULL) OR "
            "(link_type = 'payment_to_invoice' AND payment_id IS NOT NULL AND goods_receipt_id IS NULL AND invoice_id IS NULL)"
            ")",
            name="valid_doc_link_state_source_fk",
        ),
        CheckConstraint(
            "("
            "(status IN ('unmatched', 'ambiguous', 'not_applicable') AND target_purchase_order_id IS NULL AND target_goods_receipt_id IS NULL AND target_invoice_id IS NULL) OR "
            "(status IN ('matched', 'manually_linked') AND ("
            "(link_type IN ('gr_to_po', 'invoice_to_po') AND target_purchase_order_id IS NOT NULL AND target_goods_receipt_id IS NULL AND target_invoice_id IS NULL) OR "
            "(link_type = 'invoice_to_gr' AND target_purchase_order_id IS NULL AND target_invoice_id IS NULL) OR "
            "(link_type = 'payment_to_invoice' AND target_invoice_id IS NOT NULL AND target_purchase_order_id IS NULL AND target_goods_receipt_id IS NULL)"
            "))"
            ")",
            name="valid_doc_link_state_target_fk",
        ),
        Index(
            "ix_doc_link_states_uq_gr_to_po",
            "workspace_id",
            "goods_receipt_id",
            unique=True,
            postgresql_where=text("link_type = 'gr_to_po'"),
        ),
        Index(
            "ix_doc_link_states_uq_inv_to_po",
            "workspace_id",
            "invoice_id",
            unique=True,
            postgresql_where=text("link_type = 'invoice_to_po'"),
        ),
        Index(
            "ix_doc_link_states_uq_inv_to_gr",
            "workspace_id",
            "invoice_id",
            unique=True,
            postgresql_where=text("link_type = 'invoice_to_gr'"),
        ),
        Index(
            "ix_doc_link_states_uq_pay_to_inv",
            "workspace_id",
            "payment_id",
            unique=True,
            postgresql_where=text("link_type = 'payment_to_invoice'"),
        ),
        Index(
            "ix_doc_link_states_ws_status_type",
            "workspace_id",
            "status",
            "link_type",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    link_type: Mapped[DocumentLinkType] = mapped_column(
        _str_enum(DocumentLinkType),
        nullable=False,
    )
    goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[DocumentLinkStatus] = mapped_column(
        _str_enum(DocumentLinkStatus),
        nullable=False,
    )
    candidate_ids_json: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    mismatch_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    resolved_by: Mapped["User | None"] = relationship()


class DocumentLinkHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only audit history of relationship matching and manual link changes."""

    __tablename__ = "document_link_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_src_gr",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_src_inv",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "payment_id"],
            ["payments.workspace_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_src_pay",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_tgt_po",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_tgt_gr",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "target_invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_doc_link_history_tgt_inv",
        ),
        CheckConstraint(
            "link_type IN ('gr_to_po', 'invoice_to_po', 'invoice_to_gr', 'payment_to_invoice')",
            name="valid_doc_link_history_type",
        ),
        CheckConstraint(
            "(previous_status IS NULL) OR (previous_status IN ('unmatched', 'ambiguous', 'matched', 'manually_linked', 'not_applicable'))",
            name="valid_doc_link_history_prev_status",
        ),
        CheckConstraint(
            "new_status IN ('unmatched', 'ambiguous', 'matched', 'manually_linked', 'not_applicable')",
            name="valid_doc_link_history_new_status",
        ),
        CheckConstraint(
            "matching_method IN ('exact_ref', 'back_link', 'manual', 'unlink', 'relink')",
            name="valid_doc_link_history_method",
        ),
        CheckConstraint(
            "("
            "(link_type = 'gr_to_po' AND goods_receipt_id IS NOT NULL AND invoice_id IS NULL AND payment_id IS NULL) OR "
            "(link_type IN ('invoice_to_po', 'invoice_to_gr') AND invoice_id IS NOT NULL AND goods_receipt_id IS NULL AND payment_id IS NULL) OR "
            "(link_type = 'payment_to_invoice' AND payment_id IS NOT NULL AND goods_receipt_id IS NULL AND invoice_id IS NULL)"
            ")",
            name="valid_doc_link_history_source_fk",
        ),
        CheckConstraint(
            "("
            "(new_status IN ('unmatched', 'ambiguous', 'not_applicable') AND target_purchase_order_id IS NULL AND target_goods_receipt_id IS NULL AND target_invoice_id IS NULL) OR "
            "(new_status IN ('matched', 'manually_linked') AND ("
            "(link_type IN ('gr_to_po', 'invoice_to_po') AND target_purchase_order_id IS NOT NULL AND target_goods_receipt_id IS NULL AND target_invoice_id IS NULL) OR "
            "(link_type = 'invoice_to_gr' AND target_purchase_order_id IS NULL AND target_invoice_id IS NULL) OR "
            "(link_type = 'payment_to_invoice' AND target_invoice_id IS NOT NULL AND target_purchase_order_id IS NULL AND target_goods_receipt_id IS NULL)"
            "))"
            ")",
            name="valid_doc_link_history_target_fk",
        ),
        Index(
            "ix_doc_link_history_ws_gr",
            "workspace_id",
            "goods_receipt_id",
            "created_at",
            postgresql_where=text("goods_receipt_id IS NOT NULL"),
        ),
        Index(
            "ix_doc_link_history_ws_inv",
            "workspace_id",
            "invoice_id",
            "created_at",
            postgresql_where=text("invoice_id IS NOT NULL"),
        ),
        Index(
            "ix_doc_link_history_ws_pay",
            "workspace_id",
            "payment_id",
            "created_at",
            postgresql_where=text("payment_id IS NOT NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    link_type: Mapped[DocumentLinkType] = mapped_column(
        _str_enum(DocumentLinkType),
        nullable=False,
    )
    goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    original_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    previous_status: Mapped[DocumentLinkStatus | None] = mapped_column(
        _str_enum(DocumentLinkStatus),
        nullable=True,
    )
    new_status: Mapped[DocumentLinkStatus] = mapped_column(
        _str_enum(DocumentLinkStatus),
        nullable=False,
    )
    matching_method: Mapped[DocumentLinkMethod] = mapped_column(
        _str_enum(DocumentLinkMethod),
        nullable=False,
    )
    candidates_json: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    actor: Mapped["User | None"] = relationship()


class DocumentChangeSet(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Document-level proposed update change set requiring explicit reviewer decision."""

    __tablename__ = "document_change_sets"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "id",
            name="uq_doc_change_sets_workspace_id_id",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "purchase_order_id"],
            ["purchase_orders.workspace_id", "purchase_orders.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "goods_receipt_id"],
            ["goods_receipts.workspace_id", "goods_receipts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "invoice_id"],
            ["invoices.workspace_id", "invoices.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "payment_id"],
            ["payments.workspace_id", "payments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "document_type IN ('purchase_order', 'goods_receipt', 'invoice', 'payment')",
            name="valid_doc_change_set_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected')",
            name="valid_doc_change_set_status",
        ),
        CheckConstraint(
            "base_revision_number >= 1",
            name="positive_doc_change_set_base_rev",
        ),
        CheckConstraint(
            "("
            "(document_type = 'purchase_order' AND purchase_order_id IS NOT NULL AND goods_receipt_id IS NULL AND invoice_id IS NULL AND payment_id IS NULL) OR "
            "(document_type = 'goods_receipt' AND goods_receipt_id IS NOT NULL AND purchase_order_id IS NULL AND invoice_id IS NULL AND payment_id IS NULL) OR "
            "(document_type = 'invoice' AND invoice_id IS NOT NULL AND purchase_order_id IS NULL AND goods_receipt_id IS NULL AND payment_id IS NULL) OR "
            "(document_type = 'payment' AND payment_id IS NOT NULL AND purchase_order_id IS NULL AND goods_receipt_id IS NULL AND invoice_id IS NULL)"
            ")",
            name="valid_doc_change_set_target_fk",
        ),
        Index(
            "ix_doc_change_sets_ws_batch_status",
            "workspace_id",
            "import_batch_id",
            "status",
        ),
        Index(
            "ix_doc_change_sets_uq_pending_po",
            "workspace_id",
            "purchase_order_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND purchase_order_id IS NOT NULL"),
        ),
        Index(
            "ix_doc_change_sets_uq_pending_gr",
            "workspace_id",
            "goods_receipt_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND goods_receipt_id IS NOT NULL"),
        ),
        Index(
            "ix_doc_change_sets_uq_pending_inv",
            "workspace_id",
            "invoice_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND invoice_id IS NOT NULL"),
        ),
        Index(
            "ix_doc_change_sets_uq_pending_pay",
            "workspace_id",
            "payment_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND payment_id IS NOT NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    document_type: Mapped[FinancialDocumentType] = mapped_column(
        _str_enum(FinancialDocumentType),
        nullable=False,
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    base_revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ChangeSetStatus] = mapped_column(
        _str_enum(ChangeSetStatus),
        nullable=False,
        default=ChangeSetStatus.PENDING,
        server_default=text("'pending'"),
    )
    original_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    proposed_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    diff_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    purchase_order: Mapped["PurchaseOrder | None"] = relationship(
        overlaps="import_batch",
    )
    goods_receipt: Mapped["GoodsReceipt | None"] = relationship(
        overlaps="import_batch,purchase_order",
    )
    invoice: Mapped["Invoice | None"] = relationship(
        overlaps="goods_receipt,import_batch,purchase_order",
    )
    payment: Mapped["Payment | None"] = relationship(
        overlaps="goods_receipt,import_batch,invoice,purchase_order",
    )
    resolved_by: Mapped["User | None"] = relationship()
    record_links: Mapped[list["DocumentChangeSetRecord"]] = relationship(
        back_populates="change_set",
        overlaps="goods_receipt,invoice,payment,purchase_order",
    )


class DocumentChangeSetRecord(UUIDPrimaryKeyMixin, Base):
    """Associates contributing ImportRecord rows with a DocumentChangeSet."""

    __tablename__ = "document_change_set_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "change_set_id"],
            ["document_change_sets.workspace_id", "document_change_sets.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id",
            "import_record_id",
            name="uq_doc_change_set_records_ws_record",
        ),
        Index(
            "ix_doc_change_set_records_ws_cs",
            "workspace_id",
            "change_set_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    change_set_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    change_set: Mapped["DocumentChangeSet"] = relationship(
        back_populates="record_links",
    )
    import_record: Mapped["ImportRecord"] = relationship(
        overlaps="record_links,change_set",
    )
