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
