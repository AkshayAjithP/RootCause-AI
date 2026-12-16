"""Enumerations for M03 financial data imports and core financial documents."""

from enum import StrEnum


class FinancialDocumentType(StrEnum):
    """Supported financial document domains for import and reconciliation."""

    PURCHASE_ORDER = "purchase_order"
    GOODS_RECEIPT = "goods_receipt"
    INVOICE = "invoice"
    PAYMENT = "payment"


class ImportBatchStatus(StrEnum):
    """Lifecycle states of a workspace import batch."""

    PENDING = "pending"
    VALIDATING = "validating"
    VALIDATED = "validated"
    IMPORTING = "importing"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"


class ImportRecordStatus(StrEnum):
    """Processing status of an individual source row within an import file."""

    PENDING = "pending"
    VALID = "valid"
    INVALID = "invalid"
    PERSISTED = "persisted"
    DUPLICATE_SKIPPED = "duplicate_skipped"
    CONFLICT_PENDING = "conflict_pending"
    SUPERSEDED = "superseded"


class ValidationSeverity(StrEnum):
    """Severity level for row-level or file-level validation issues."""

    ERROR = "error"
    WARNING = "warning"


class StorageProvider(StrEnum):
    """Private object-storage backend storing raw uploaded import files."""

    LOCAL = "local"
    GCS = "gcs"


class InvoiceSubtype(StrEnum):
    """Distinguishes standard vendor invoices from credit notes."""

    STANDARD_INVOICE = "standard_invoice"
    CREDIT_NOTE = "credit_note"


class FinancialDirection(StrEnum):
    """Explicit payable impact direction for invoices and credit notes."""

    DEBIT = "debit"
    CREDIT = "credit"


class DocumentChangeType(StrEnum):
    """Provenance and revision-history action recorded for a financial document."""

    CREATED = "created"
    LINE_ADDED = "line_added"
    CONFIRMED_UPDATE = "confirmed_update"


class DocumentLinkType(StrEnum):
    """Supported financial document-to-document relationship types."""

    GR_TO_PO = "gr_to_po"
    INVOICE_TO_PO = "invoice_to_po"
    INVOICE_TO_GR = "invoice_to_gr"
    PAYMENT_TO_INVOICE = "payment_to_invoice"


class DocumentLinkStatus(StrEnum):
    """Current resolution status of a financial document relationship."""

    UNMATCHED = "unmatched"
    AMBIGUOUS = "ambiguous"
    MATCHED = "matched"
    MANUALLY_LINKED = "manually_linked"
    NOT_APPLICABLE = "not_applicable"


class DocumentLinkSource(StrEnum):
    """Origin of an invoice-to-goods-receipt link."""

    AUTO = "auto"
    MANUAL = "manual"


class DocumentLinkMethod(StrEnum):
    """Matching or resolution method recorded in relationship audit history."""

    EXACT_REF = "exact_ref"
    BACK_LINK = "back_link"
    MANUAL = "manual"
    UNLINK = "unlink"
    RELINK = "relink"


class ChangeSetStatus(StrEnum):
    """Resolution lifecycle state for a document-level change set."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class VendorResolutionStatus(StrEnum):
    """Resolution lifecycle state for an ambiguous vendor identity case."""

    PENDING = "pending"
    RESOLVED = "resolved"
    REJECTED = "rejected"
