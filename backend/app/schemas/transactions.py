"""Pydantic request and response schemas for WP-06.4 Transaction, Resolution & Linking APIs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.financial_enums import (
    ChangeSetStatus,
    DocumentChangeType,
    DocumentLinkMethod,
    DocumentLinkSource,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDirection,
    FinancialDocumentType,
    ImportBatchStatus,
    ImportRecordStatus,
    InvoiceSubtype,
    VendorResolutionStatus,
)


class CommitBatchResponse(BaseModel):
    """Summary returned when committing eligible validated records of an import batch."""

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
    group_errors: list[str] = Field(default_factory=list)


class VendorSummaryResponse(BaseModel):
    """Workspace-scoped vendor summary."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    vendor_code: str | None = None
    canonical_name: str
    normalized_name: str
    tax_id: str | None = None
    is_active: bool
    created_at: datetime


class PaginatedVendorsResponse(BaseModel):
    """Paginated list of workspace vendors."""

    items: list[VendorSummaryResponse]
    total: int
    limit: int
    offset: int


class VendorAliasResponse(BaseModel):
    """Confirmed vendor alias entry."""

    id: uuid.UUID
    vendor_id: uuid.UUID
    alias_name: str
    normalized_alias: str
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime


class VendorDetailResponse(VendorSummaryResponse):
    """Vendor detail including confirmed aliases."""

    aliases: list[VendorAliasResponse] = Field(default_factory=list)


class CreateVendorAliasRequest(BaseModel):
    """Request to register a confirmed alias for an existing workspace vendor."""

    alias_name: str = Field(..., min_length=1, max_length=255)


class TransactionSummaryResponse(BaseModel):
    """Unified summary row for the workspace financial transaction ledger."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    document_type: FinancialDocumentType
    document_number: str
    vendor_id: uuid.UUID
    vendor_name: str
    vendor_code: str | None = None
    currency: str | None = None
    amount: Decimal | None = None
    document_date: date
    status: str
    revision_number: int
    document_subtype: InvoiceSubtype | None = None
    financial_direction: FinancialDirection | None = None
    reference_po: str | None = None
    reference_gr: str | None = None
    reference_invoice: str | None = None
    created_at: datetime


class PaginatedTransactionsResponse(BaseModel):
    """Paginated financial transaction list."""

    items: list[TransactionSummaryResponse]
    total: int
    limit: int
    offset: int


class TransactionLineResponse(BaseModel):
    """Line item belonging to a Purchase Order, Goods Receipt, or Invoice."""

    id: uuid.UUID
    line_number: int
    item_reference: str | None = None
    description: str | None = None
    quantity: Decimal | None = None
    unit_of_measure: str | None = None
    unit_price: Decimal | None = None
    tax_amount: Decimal | None = None
    line_total: Decimal | None = None
    po_line_number_ref: int | None = None
    purchase_order_line_id: uuid.UUID | None = None
    receipt_date: date | None = None


class TransactionRevisionResponse(BaseModel):
    """Revision history entry for a financial document."""

    id: uuid.UUID
    revision_number: int
    change_type: DocumentChangeType
    import_batch_id: uuid.UUID
    import_record_id: uuid.UUID
    confirmed_by_user_id: uuid.UUID | None = None
    confirmed_at: datetime | None = None
    created_at: datetime


class TransactionProvenanceResponse(BaseModel):
    """Safe source-row provenance without exposing internal storage paths."""

    import_record_id: uuid.UUID
    import_batch_id: uuid.UUID
    import_file_id: uuid.UUID
    original_filename: str
    row_number: int
    status: ImportRecordStatus


class DocumentLinkStateResponse(BaseModel):
    """Current relationship state for a financial document."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    link_type: DocumentLinkType
    goods_receipt_id: uuid.UUID | None = None
    invoice_id: uuid.UUID | None = None
    payment_id: uuid.UUID | None = None
    target_purchase_order_id: uuid.UUID | None = None
    target_goods_receipt_id: uuid.UUID | None = None
    target_invoice_id: uuid.UUID | None = None
    external_reference: str | None = None
    status: DocumentLinkStatus
    candidate_ids: list[str] = Field(default_factory=list)
    mismatch_reason: str | None = None
    resolved_by_user_id: uuid.UUID | None = None
    resolved_at: datetime | None = None
    updated_at: datetime


class PaginatedLinkStatesResponse(BaseModel):
    """Paginated list of document link states."""

    items: list[DocumentLinkStateResponse]
    total: int
    limit: int
    offset: int


class DocumentLinkHistoryResponse(BaseModel):
    """Append-only relationship history entry."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    link_type: DocumentLinkType
    goods_receipt_id: uuid.UUID | None = None
    invoice_id: uuid.UUID | None = None
    payment_id: uuid.UUID | None = None
    target_purchase_order_id: uuid.UUID | None = None
    target_goods_receipt_id: uuid.UUID | None = None
    target_invoice_id: uuid.UUID | None = None
    original_reference: str | None = None
    previous_status: DocumentLinkStatus | None = None
    new_status: DocumentLinkStatus
    matching_method: DocumentLinkMethod
    candidates: list[str] = Field(default_factory=list)
    reason: str | None = None
    actor_user_id: uuid.UUID | None = None
    created_at: datetime


class PaginatedLinkHistoryResponse(BaseModel):
    """Paginated relationship audit history."""

    items: list[DocumentLinkHistoryResponse]
    total: int
    limit: int
    offset: int


class InvoiceGrLinkItemResponse(BaseModel):
    """Explicit M:N Invoice-to-Goods-Receipt link summary."""

    id: uuid.UUID
    invoice_id: uuid.UUID
    goods_receipt_id: uuid.UUID
    link_source: DocumentLinkSource
    linked_by_user_id: uuid.UUID | None = None
    linked_at: datetime
    notes: str | None = None


class TransactionDetailResponse(BaseModel):
    """Full financial document detail including lines, links, provenance, and revisions."""

    document: TransactionSummaryResponse
    header_details: dict[str, Any]
    lines: list[TransactionLineResponse] = Field(default_factory=list)
    link_states: list[DocumentLinkStateResponse] = Field(default_factory=list)
    invoice_gr_links: list[InvoiceGrLinkItemResponse] = Field(default_factory=list)
    link_history: list[DocumentLinkHistoryResponse] = Field(default_factory=list)
    revisions: list[TransactionRevisionResponse] = Field(default_factory=list)
    provenance: list[TransactionProvenanceResponse] = Field(default_factory=list)


class VendorResolutionCaseSummaryResponse(BaseModel):
    """Summary of an ambiguous vendor identity case."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    import_batch_id: uuid.UUID
    vendor_code_raw: str | None = None
    vendor_name_raw: str | None = None
    ambiguity_reason: str
    candidate_vendor_ids: list[str] = Field(default_factory=list)
    status: VendorResolutionStatus
    resolved_vendor_id: uuid.UUID | None = None
    save_alias: bool
    resolved_by_user_id: uuid.UUID | None = None
    resolved_at: datetime | None = None
    resolution_reason: str | None = None
    created_at: datetime


class PaginatedVendorResolutionCasesResponse(BaseModel):
    """Paginated vendor resolution cases."""

    items: list[VendorResolutionCaseSummaryResponse]
    total: int
    limit: int
    offset: int


class HeldImportRecordSummary(BaseModel):
    """Import record held by a vendor resolution case or change set."""

    id: uuid.UUID
    import_file_id: uuid.UUID
    row_number: int
    status: ImportRecordStatus
    normalized_payload: dict[str, Any] | None = None


class VendorResolutionCaseDetailResponse(VendorResolutionCaseSummaryResponse):
    """Detailed vendor resolution case with candidates and held records."""

    candidate_vendors: list[VendorSummaryResponse] = Field(default_factory=list)
    held_records: list[HeldImportRecordSummary] = Field(default_factory=list)


class ResolveVendorCaseRequest(BaseModel):
    """Resolution decision for an ambiguous vendor identity case."""

    action: Literal["select_existing", "create_new", "reject"]
    vendor_id: uuid.UUID | None = None
    canonical_name: str | None = Field(default=None, min_length=1, max_length=255)
    vendor_code: str | None = Field(default=None, max_length=128)
    save_alias: bool = False
    reason: str = Field(..., min_length=1, max_length=1000)


class DocumentChangeSetSummaryResponse(BaseModel):
    """Summary of a document-level proposed update change set."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    import_batch_id: uuid.UUID
    document_type: FinancialDocumentType
    purchase_order_id: uuid.UUID | None = None
    goods_receipt_id: uuid.UUID | None = None
    invoice_id: uuid.UUID | None = None
    payment_id: uuid.UUID | None = None
    base_revision_number: int
    status: ChangeSetStatus
    diff_summary_json: dict[str, Any]
    resolved_by_user_id: uuid.UUID | None = None
    resolved_at: datetime | None = None
    resolution_reason: str | None = None
    created_at: datetime


class PaginatedDocumentChangeSetsResponse(BaseModel):
    """Paginated list of document change sets."""

    items: list[DocumentChangeSetSummaryResponse]
    total: int
    limit: int
    offset: int


class DocumentChangeSetDetailResponse(DocumentChangeSetSummaryResponse):
    """Full change set including original/proposed snapshots and contributing records."""

    original_snapshot_json: dict[str, Any]
    proposed_snapshot_json: dict[str, Any]
    contributing_records: list[HeldImportRecordSummary] = Field(default_factory=list)


class ResolveChangeSetRequest(BaseModel):
    """Reviewer decision on a pending document change set."""

    action: Literal["accept", "reject"]
    reason: str = Field(..., min_length=1, max_length=1000)


class ManualLinkRequest(BaseModel):
    """Explicit manual relationship link request."""

    link_type: DocumentLinkType
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID
    reason: str = Field(..., min_length=1, max_length=1000)


class ManualUnlinkRequest(BaseModel):
    """Explicit manual relationship unlink request."""

    link_type: DocumentLinkType
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID | None = None
    reason: str = Field(..., min_length=1, max_length=1000)
