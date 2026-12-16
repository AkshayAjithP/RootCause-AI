"""Identifier, text, and invoice subtype normalizers preserving raw provenance."""

from __future__ import annotations

from app.models.financial_enums import FinancialDirection, InvoiceSubtype
from app.services.normalization.models import NormalizationStatus

_SUBTYPE_ALIASES: dict[str, InvoiceSubtype] = {
    "standard": InvoiceSubtype.STANDARD_INVOICE,
    "standard_invoice": InvoiceSubtype.STANDARD_INVOICE,
    "invoice": InvoiceSubtype.STANDARD_INVOICE,
    "inv": InvoiceSubtype.STANDARD_INVOICE,
    "credit_note": InvoiceSubtype.CREDIT_NOTE,
    "credit note": InvoiceSubtype.CREDIT_NOTE,
    "credit_memo": InvoiceSubtype.CREDIT_NOTE,
    "credit memo": InvoiceSubtype.CREDIT_NOTE,
    "cn": InvoiceSubtype.CREDIT_NOTE,
    "cr": InvoiceSubtype.CREDIT_NOTE,
}


def normalize_identifier(
    raw: str | None,
    *,
    max_length: int = 128,
) -> tuple[str | None, NormalizationStatus, str | None, str | None, str | None]:
    """Preserve leading zeros, punctuation, and exact identifier structure."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = raw.strip()
    if len(cleaned) > max_length:
        return (
            None,
            "error",
            "VALUE_TOO_LONG",
            f"Identifier exceeds maximum length of {max_length} characters.",
            "identifier",
        )
    return cleaned, "normalized", None, None, "identifier_preserve_leading_zeros"


def normalize_text(
    raw: str | None,
    *,
    max_length: int = 255,
) -> tuple[str | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize harmless outer and repeated internal whitespace without entity merging."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = " ".join(raw.strip().split())
    if len(cleaned) > max_length:
        return (
            None,
            "error",
            "VALUE_TOO_LONG",
            f"Text exceeds maximum length of {max_length} characters.",
            "whitespace_collapse",
        )
    return cleaned, "normalized", None, None, "whitespace_collapse"


def normalize_document_subtype(
    raw: str | None,
) -> tuple[tuple[str, str] | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize invoice subtype and derive financial_direction ('debit' | 'credit')."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    key = " ".join(raw.strip().lower().split())
    subtype = _SUBTYPE_ALIASES.get(key)
    if subtype is None:
        return (
            None,
            "error",
            "UNSUPPORTED_DOCUMENT_SUBTYPE",
            f"Unsupported invoice document_subtype '{raw.strip()}'.",
            "invoice_subtype",
        )
    direction = (
        FinancialDirection.CREDIT.value
        if subtype == InvoiceSubtype.CREDIT_NOTE
        else FinancialDirection.DEBIT.value
    )
    return (subtype.value, direction), "normalized", None, None, "invoice_subtype_direction"
