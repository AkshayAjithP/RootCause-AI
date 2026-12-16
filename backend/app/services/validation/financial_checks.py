"""Decimal-safe financial consistency and date-relationship checks (WP-05.1)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models.financial_enums import (
    FinancialDirection,
    FinancialDocumentType,
    InvoiceSubtype,
    ValidationSeverity,
)
from app.services.normalization.models import NormalizedFieldResult, NormalizedRowResult
from app.services.validation.models import ValidationIssueDraft

TOLERANCE_PASS = Decimal("0.01")
TOLERANCE_WARNING = Decimal("0.05")

_NON_NEGATIVE_DECIMAL_FIELDS = (
    "total_amount",
    "tax_amount",
    "subtotal_amount",
    "quantity",
    "unit_price",
    "line_tax_amount",
    "line_total",
    "received_quantity",
    "amount",
)


def _get_decimal(fields: dict[str, NormalizedFieldResult], name: str) -> Decimal | None:
    res = fields.get(name)
    if res is None or res.status != "normalized" or not isinstance(res.normalized_value, Decimal):
        return None
    return res.normalized_value


def _get_date(fields: dict[str, NormalizedFieldResult], name: str) -> date | None:
    res = fields.get(name)
    if res is None or res.status != "normalized" or not isinstance(res.normalized_value, date):
        return None
    return res.normalized_value


def _get_int(fields: dict[str, NormalizedFieldResult], name: str) -> int | None:
    res = fields.get(name)
    if res is None or res.status != "normalized" or not isinstance(res.normalized_value, int):
        return None
    return res.normalized_value


def _check_tolerance(
    *,
    expected: Decimal,
    actual: Decimal,
    field_name: str,
    warn_code: str,
    err_code: str,
    description: str,
    raw_value: str | None,
) -> ValidationIssueDraft | None:
    diff = abs(expected - actual)
    if diff <= TOLERANCE_PASS:
        return None
    if diff <= TOLERANCE_WARNING:
        return ValidationIssueDraft(
            severity=ValidationSeverity.WARNING,
            issue_code=warn_code,
            field_name=field_name,
            message=(
                f"{description}: expected {format(expected, 'f')}, "
                f"got {format(actual, 'f')} (variance {format(diff, 'f')} <= 0.05)."
            ),
            raw_value=raw_value,
        )
    return ValidationIssueDraft(
        severity=ValidationSeverity.ERROR,
        issue_code=err_code,
        field_name=field_name,
        message=(
            f"{description}: expected {format(expected, 'f')}, "
            f"got {format(actual, 'f')} (variance {format(diff, 'f')} > 0.05)."
        ),
        raw_value=raw_value,
    )


def run_financial_checks(
    document_type: FinancialDocumentType,
    normalized_row: NormalizedRowResult,
) -> list[ValidationIssueDraft]:
    """Run Decimal-safe financial consistency and date-relationship checks."""
    issues: list[ValidationIssueDraft] = []
    fields = normalized_row.fields

    # 1. Non-negative amounts & quantities (consistent with WP-01 DB CHECK constraints)
    for field_name in _NON_NEGATIVE_DECIMAL_FIELDS:
        val = _get_decimal(fields, field_name)
        if val is not None and val < Decimal("0"):
            issues.append(
                ValidationIssueDraft(
                    severity=ValidationSeverity.ERROR,
                    issue_code="NEGATIVE_AMOUNT_NOT_ALLOWED",
                    field_name=field_name,
                    message=f"Field '{field_name}' must be non-negative (credit notes use document_subtype='credit_note').",
                    raw_value=fields[field_name].raw_value,
                )
            )

    # 2. Positive line numbers
    for int_field in ("line_number", "po_line_number_ref"):
        ival = _get_int(fields, int_field)
        if ival is not None and ival < 1:
            issues.append(
                ValidationIssueDraft(
                    severity=ValidationSeverity.ERROR,
                    issue_code="INVALID_LINE_NUMBER",
                    field_name=int_field,
                    message=f"Field '{int_field}' must be >= 1.",
                    raw_value=fields[int_field].raw_value,
                )
            )

    # 3. Line math: quantity * unit_price vs line_total (PO and Invoice)
    if document_type in (
        FinancialDocumentType.PURCHASE_ORDER,
        FinancialDocumentType.INVOICE,
    ):
        qty = _get_decimal(fields, "quantity")
        unit_price = _get_decimal(fields, "unit_price")
        line_total = _get_decimal(fields, "line_total")
        if qty is not None and unit_price is not None and line_total is not None:
            expected_line = qty * unit_price
            issue = _check_tolerance(
                expected=expected_line,
                actual=line_total,
                field_name="line_total",
                warn_code="LINE_TOTAL_VARIANCE_WARNING",
                err_code="LINE_TOTAL_MISMATCH",
                description="Line quantity * unit_price does not match line_total",
                raw_value=fields["line_total"].raw_value,
            )
            if issue is not None:
                issues.append(issue)

    # 4. Invoice header math & credit-note direction consistency
    if document_type == FinancialDocumentType.INVOICE:
        subtotal = _get_decimal(fields, "subtotal_amount")
        tax = _get_decimal(fields, "tax_amount") or Decimal("0")
        total = _get_decimal(fields, "total_amount")
        if subtotal is not None and total is not None:
            expected_total = subtotal + tax
            issue = _check_tolerance(
                expected=expected_total,
                actual=total,
                field_name="total_amount",
                warn_code="INVOICE_TOTAL_VARIANCE_WARNING",
                err_code="INVOICE_TOTAL_MISMATCH",
                description="Invoice subtotal_amount + tax_amount does not match total_amount",
                raw_value=fields["total_amount"].raw_value,
            )
            if issue is not None:
                issues.append(issue)

        subtype_val = normalized_row.normalized_payload.get("document_subtype")
        direction_val = normalized_row.normalized_payload.get("financial_direction")
        if subtype_val is not None:
            expected_dir = (
                FinancialDirection.CREDIT.value
                if subtype_val == InvoiceSubtype.CREDIT_NOTE.value
                else FinancialDirection.DEBIT.value
            )
            if direction_val != expected_dir:
                issues.append(
                    ValidationIssueDraft(
                        severity=ValidationSeverity.ERROR,
                        issue_code="INCONSISTENT_SUBTYPE_DIRECTION",
                        field_name="document_subtype",
                        message="Invoice document_subtype and financial_direction are inconsistent.",
                        raw_value=str(subtype_val),
                    )
                )

        inv_date = _get_date(fields, "invoice_date")
        due_date = _get_date(fields, "due_date")
        if inv_date is not None and due_date is not None and due_date < inv_date:
            issues.append(
                ValidationIssueDraft(
                    severity=ValidationSeverity.WARNING,
                    issue_code="DUE_DATE_BEFORE_INVOICE_DATE",
                    field_name="due_date",
                    message=f"due_date ({due_date.isoformat()}) is earlier than invoice_date ({inv_date.isoformat()}).",
                    raw_value=fields["due_date"].raw_value,
                )
            )

    # 5. Purchase Order date relationship
    if document_type == FinancialDocumentType.PURCHASE_ORDER:
        order_date = _get_date(fields, "order_date")
        delivery_date = _get_date(fields, "expected_delivery_date")
        if order_date is not None and delivery_date is not None and delivery_date < order_date:
            issues.append(
                ValidationIssueDraft(
                    severity=ValidationSeverity.WARNING,
                    issue_code="DELIVERY_DATE_BEFORE_ORDER_DATE",
                    field_name="expected_delivery_date",
                    message=(
                        f"expected_delivery_date ({delivery_date.isoformat()}) is earlier than "
                        f"order_date ({order_date.isoformat()})."
                    ),
                    raw_value=fields["expected_delivery_date"].raw_value,
                )
            )

    return issues
