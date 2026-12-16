"""Row and document normalization engine composing canonical field rules."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from typing import Any

from app.models.financial_enums import FinancialDocumentType
from app.services.normalization.currency import normalize_currency
from app.services.normalization.dates import normalize_date
from app.services.normalization.models import (
    NormalizationOptions,
    NormalizedFieldResult,
    NormalizedRowResult,
    to_json_compatible,
)
from app.services.normalization.numbers import normalize_decimal, normalize_integer
from app.services.normalization.text import (
    normalize_document_subtype,
    normalize_identifier,
    normalize_text,
)
from app.services.parsers.canonical_fields import get_canonical_fields
from app.services.parsers.models import ParsedRow

_IDENTIFIER_FIELDS = frozenset(
    {
        "po_number",
        "gr_number",
        "invoice_number",
        "payment_reference",
        "po_number_ref",
        "gr_number_ref",
        "invoice_number_ref",
        "vendor_code_raw",
        "item_reference",
    }
)

_TEXT_MAX_LENGTHS: dict[str, int] = {
    "vendor_name_raw": 255,
    "description": 500,
    "unit_of_measure": 32,
    "payment_method": 64,
    "status": 32,
}


def compute_row_hash(raw_mapped_fields: dict[str, str | None]) -> str:
    """Compute a deterministic SHA-256 hash independent of physical row position."""
    canonical_json = json.dumps(
        raw_mapped_fields,
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


def _normalize_single_field(
    *,
    canonical_field: str,
    expected_type: str,
    source_column: str | None,
    raw_value: str | None,
    source_row_number: int,
    options: NormalizationOptions,
) -> tuple[NormalizedFieldResult, dict[str, Any]]:
    """Normalize one mapped field and return (result, extra_payload_fields)."""
    extra: dict[str, Any] = {}

    if canonical_field == "currency":
        val, status, err_code, err_msg, rule = normalize_currency(raw_value)
    elif canonical_field == "document_subtype":
        sub_pair, status, err_code, err_msg, rule = normalize_document_subtype(raw_value)
        if sub_pair is not None:
            val, direction = sub_pair
            extra["financial_direction"] = direction
        else:
            val = None
    elif expected_type == "date":
        val, status, err_code, err_msg, rule = normalize_date(
            raw_value,
            date_format=options.date_format,
        )
    elif expected_type == "decimal":
        val, status, err_code, err_msg, rule = normalize_decimal(
            raw_value,
            decimal_format=options.decimal_format,
        )
    elif expected_type == "integer":
        val, status, err_code, err_msg, rule = normalize_integer(raw_value)
    elif canonical_field in _IDENTIFIER_FIELDS:
        val, status, err_code, err_msg, rule = normalize_identifier(raw_value, max_length=128)
    else:
        max_len = _TEXT_MAX_LENGTHS.get(canonical_field, 255)
        val, status, err_code, err_msg, rule = normalize_text(raw_value, max_length=max_len)

    return (
        NormalizedFieldResult(
            canonical_field=canonical_field,
            source_column=source_column,
            raw_value=raw_value,
            normalized_value=val,
            status=status,
            error_code=err_code,
            error_message=err_msg,
            applied_rule=rule,
            source_row_number=source_row_number,
        ),
        extra,
    )


def normalize_row(
    *,
    document_type: FinancialDocumentType,
    field_mappings: dict[str, str],
    row: ParsedRow,
    options: NormalizationOptions | None = None,
) -> NormalizedRowResult:
    """Normalize one parsed row deterministically while preserving raw provenance."""
    opts = options or NormalizationOptions()
    specs = {spec.name: spec for spec in get_canonical_fields(document_type)}

    mapped_sources = set(field_mappings.values())
    unmapped_raw: dict[str, str | None] = {
        col: val for col, val in row.cells.items() if col not in mapped_sources
    }

    raw_mapped: dict[str, str | None] = {}
    fields: dict[str, NormalizedFieldResult] = {}
    normalized_payload: dict[str, Any] = {}
    issues: list[NormalizedFieldResult] = []

    for canonical_field, source_col in field_mappings.items():
        spec = specs.get(canonical_field)
        if spec is None:
            continue
        raw_val = row.cells.get(source_col)
        raw_mapped[canonical_field] = raw_val

        field_res, extra = _normalize_single_field(
            canonical_field=canonical_field,
            expected_type=spec.expected_type,
            source_column=source_col,
            raw_value=raw_val,
            source_row_number=row.source_row_number,
            options=opts,
        )
        fields[canonical_field] = field_res
        normalized_payload[canonical_field] = to_json_compatible(field_res.normalized_value)
        for k, v in extra.items():
            normalized_payload[k] = v

        if field_res.status in ("error", "ambiguous"):
            issues.append(field_res)

    if unmapped_raw:
        normalized_payload["unmapped_raw"] = unmapped_raw

    return NormalizedRowResult(
        source_row_number=row.source_row_number,
        row_hash=compute_row_hash(raw_mapped),
        status="failed" if issues else "normalized",
        fields=fields,
        normalized_payload=normalized_payload,
        raw_payload=dict(row.cells),
        unmapped_raw=unmapped_raw,
        issues=issues,
    )


def normalize_rows(
    *,
    document_type: FinancialDocumentType,
    field_mappings: dict[str, str],
    rows: Iterable[ParsedRow],
    options: NormalizationOptions | None = None,
) -> Iterator[NormalizedRowResult]:
    """Stream-normalize an iterable of ParsedRow objects in bounded memory."""
    opts = options or NormalizationOptions()
    for row in rows:
        yield normalize_row(
            document_type=document_type,
            field_mappings=field_mappings,
            row=row,
            options=opts,
        )
