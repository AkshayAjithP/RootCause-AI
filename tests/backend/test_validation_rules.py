"""Unit tests for WP-05.1 pure validation rules and financial consistency checks."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.financial_enums import FinancialDocumentType, ValidationSeverity  # noqa: E402
from app.services.normalization.engine import normalize_row  # noqa: E402
from app.services.parsers.models import ParsedRow  # noqa: E402
from app.services.validation.rules import (  # noqa: E402
    check_intra_batch_header_consistency,
    validate_normalized_row,
)


def test_line_math_tolerance_bands_and_date_warnings():
    mapping = {
        "invoice_number": "inv_no",
        "vendor_name_raw": "vendor",
        "currency": "curr",
        "subtotal_amount": "sub",
        "tax_amount": "tax",
        "total_amount": "total",
        "invoice_date": "inv_date",
        "due_date": "due_date",
        "description": "desc",
        "quantity": "qty",
        "unit_price": "price",
        "line_total": "line_total",
    }

    # 1) <= 0.01 diff passes; due_date < invoice_date emits WARNING
    row_pass = ParsedRow(
        source_row_number=2,
        cells={
            "inv_no": "INV-1",
            "vendor": "Acme",
            "curr": "USD",
            "sub": "100.00",
            "tax": "10.00",
            "total": "110.01",  # 0.01 diff -> pass
            "inv_date": "2026-12-10",
            "due_date": "2026-12-01",  # warning
            "desc": "Item A",
            "qty": "2",
            "price": "50.00",
            "line_total": "100.00",
        },
        raw_values=[],
    )
    norm_pass = normalize_row(
        document_type=FinancialDocumentType.INVOICE,
        field_mappings=mapping,
        row=row_pass,
    )
    issues_pass = validate_normalized_row(
        document_type=FinancialDocumentType.INVOICE,
        normalized_row=norm_pass,
        line_mapping_active=True,
    )
    assert len(issues_pass) == 1
    assert issues_pass[0].severity == ValidationSeverity.WARNING
    assert issues_pass[0].issue_code == "DUE_DATE_BEFORE_INVOICE_DATE"

    # 2) > 0.01 and <= 0.05 -> WARNING; > 0.05 -> ERROR
    row_warn_err = ParsedRow(
        source_row_number=3,
        cells={
            **row_pass.cells,
            "due_date": "2026-12-20",
            "line_total": "100.03",  # 0.03 diff -> warning
            "total": "110.10",  # 0.10 diff -> error
        },
        raw_values=[],
    )
    norm_we = normalize_row(
        document_type=FinancialDocumentType.INVOICE,
        field_mappings=mapping,
        row=row_warn_err,
    )
    issues_we = validate_normalized_row(
        document_type=FinancialDocumentType.INVOICE,
        normalized_row=norm_we,
        line_mapping_active=True,
    )
    by_code = {i.issue_code: i for i in issues_we}
    assert by_code["LINE_TOTAL_VARIANCE_WARNING"].severity == ValidationSeverity.WARNING
    assert by_code["INVOICE_TOTAL_MISMATCH"].severity == ValidationSeverity.ERROR


def test_required_fields_negative_amounts_and_intra_batch_header_conflict():
    mapping = {
        "po_number": "po_no",
        "vendor_name_raw": "vendor",
        "currency": "curr",
        "total_amount": "total",
        "order_date": "odate",
    }
    bad_row = ParsedRow(
        source_row_number=2,
        cells={
            "po_no": "",  # missing required
            "vendor": "Acme",
            "curr": "USD",
            "total": "-50.00",  # negative not allowed
            "odate": "03/04/2026",  # ambiguous date -> NORMALIZATION_AMBIGUOUS_DATE
        },
        raw_values=[],
    )
    norm = normalize_row(
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        field_mappings=mapping,
        row=bad_row,
    )
    issues = validate_normalized_row(
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        normalized_row=norm,
        line_mapping_active=False,
    )
    codes = {i.issue_code for i in issues}
    assert "MISSING_REQUIRED_FIELD" in codes
    assert "NEGATIVE_AMOUNT_NOT_ALLOWED" in codes
    assert "NORMALIZATION_AMBIGUOUS_DATE" in codes

    # Intra-batch conflicting header check
    seen: dict = {}
    assert (
        check_intra_batch_header_consistency(
            document_type=FinancialDocumentType.PURCHASE_ORDER,
            normalized_payload={"po_number": "PO-1", "vendor_name_raw": "Acme", "currency": "USD", "total_amount": "100", "order_date": "2026-12-01"},
            seen_headers=seen,
        )
        is None
    )
    conflict = check_intra_batch_header_consistency(
        document_type=FinancialDocumentType.PURCHASE_ORDER,
        normalized_payload={"po_number": "PO-1", "vendor_name_raw": "Acme", "currency": "EUR", "total_amount": "100", "order_date": "2026-12-01"},
        seen_headers=seen,
    )
    assert conflict is not None and conflict.issue_code == "INCONSISTENT_HEADER_ACROSS_ROWS"
