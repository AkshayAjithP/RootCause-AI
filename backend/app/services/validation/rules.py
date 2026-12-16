"""Required-field, normalization-translation, and intra-batch header rules (WP-05.1)."""

from __future__ import annotations

from typing import Any

from app.models.financial_enums import FinancialDocumentType, ValidationSeverity
from app.services.normalization.models import NormalizedRowResult
from app.services.parsers.canonical_fields import get_canonical_fields
from app.services.validation.financial_checks import run_financial_checks
from app.services.validation.models import ValidationIssueDraft

_HEADER_CONSISTENCY_KEYS: dict[FinancialDocumentType, tuple[str, ...]] = {
    FinancialDocumentType.PURCHASE_ORDER: ("vendor_name_raw", "currency", "total_amount", "order_date"),
    FinancialDocumentType.GOODS_RECEIPT: ("vendor_name_raw", "po_number_ref", "receipt_date"),
    FinancialDocumentType.INVOICE: ("vendor_name_raw", "currency", "total_amount", "invoice_date"),
    FinancialDocumentType.PAYMENT: ("vendor_name_raw", "currency", "amount", "payment_date"),
}


def extract_business_key(
    document_type: FinancialDocumentType,
    normalized_payload: dict[str, Any],
) -> tuple[str, ...] | None:
    """Extract the workspace-unique business key from a normalized row, if present."""
    if document_type == FinancialDocumentType.PURCHASE_ORDER:
        po_num = normalized_payload.get("po_number")
        return ("po", str(po_num)) if po_num else None

    if document_type == FinancialDocumentType.GOODS_RECEIPT:
        gr_num = normalized_payload.get("gr_number")
        return ("gr", str(gr_num)) if gr_num else None

    if document_type == FinancialDocumentType.INVOICE:
        inv_num = normalized_payload.get("invoice_number")
        vendor_key = (
            normalized_payload.get("vendor_code_raw")
            or normalized_payload.get("vendor_name_raw")
        )
        subtype = normalized_payload.get("document_subtype") or "standard_invoice"
        if inv_num and vendor_key:
            return ("invoice", str(vendor_key).lower(), str(inv_num), str(subtype))
        return None

    if document_type == FinancialDocumentType.PAYMENT:
        pay_ref = normalized_payload.get("payment_reference")
        return ("payment", str(pay_ref)) if pay_ref else None

    return None


def validate_normalized_row(
    *,
    document_type: FinancialDocumentType,
    normalized_row: NormalizedRowResult,
    line_mapping_active: bool,
) -> list[ValidationIssueDraft]:
    """Validate normalization results, required fields, and financial consistency."""
    issues: list[ValidationIssueDraft] = []

    # 1. Translate WP-04 normalization errors/ambiguities explicitly
    norm_failed_fields: set[str] = set()
    for field_res in normalized_row.issues:
        norm_failed_fields.add(field_res.canonical_field)
        issues.append(
            ValidationIssueDraft(
                severity=ValidationSeverity.ERROR,
                issue_code=f"NORMALIZATION_{field_res.error_code or 'ERROR'}",
                field_name=field_res.canonical_field,
                message=field_res.error_message or "Field normalization failed.",
                raw_value=field_res.raw_value,
            )
        )

    # 2. Required header and line-level field presence checks
    specs = get_canonical_fields(document_type)
    for spec in specs:
        if spec.name in norm_failed_fields:
            continue
        is_required = spec.required_mode == "always" or (
            line_mapping_active and spec.required_mode == "when_line_mapped"
        )
        if not is_required:
            continue
        field_res = normalized_row.fields.get(spec.name)
        if field_res is None or field_res.status == "empty" or field_res.normalized_value is None:
            issues.append(
                ValidationIssueDraft(
                    severity=ValidationSeverity.ERROR,
                    issue_code=(
                        "MISSING_REQUIRED_LINE_FIELD"
                        if spec.level == "line"
                        else "MISSING_REQUIRED_FIELD"
                    ),
                    field_name=spec.name,
                    message=f"Required {spec.level} field '{spec.name}' is missing or empty.",
                    raw_value=field_res.raw_value if field_res is not None else None,
                )
            )

    # 3. Financial consistency & date-relationship checks
    issues.extend(run_financial_checks(document_type, normalized_row))
    return issues


def check_intra_batch_header_consistency(
    *,
    document_type: FinancialDocumentType,
    normalized_payload: dict[str, Any],
    seen_headers: dict[tuple[str, ...], dict[str, Any]],
) -> ValidationIssueDraft | None:
    """Detect conflicting repeated header attributes for the same document key in a batch."""
    bkey = extract_business_key(document_type, normalized_payload)
    if bkey is None:
        return None

    tracked_fields = _HEADER_CONSISTENCY_KEYS[document_type]
    snapshot = {k: normalized_payload.get(k) for k in tracked_fields}

    prev = seen_headers.get(bkey)
    if prev is None:
        seen_headers[bkey] = snapshot
        return None

    mismatched = [k for k in tracked_fields if prev.get(k) != snapshot.get(k)]
    if mismatched:
        return ValidationIssueDraft(
            severity=ValidationSeverity.ERROR,
            issue_code="INCONSISTENT_HEADER_ACROSS_ROWS",
            field_name=mismatched[0],
            message=(
                f"Repeated rows for document {bkey[-1]} disagree on header field(s): "
                f"{', '.join(mismatched)}."
            ),
            raw_value=str(snapshot.get(mismatched[0])),
        )
    return None
