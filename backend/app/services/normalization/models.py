"""Result, option, and provenance data structures for data normalization."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

DecimalFormatHint = Literal["auto", "dot_decimal", "comma_decimal"]
NormalizationStatus = Literal["normalized", "empty", "error", "ambiguous"]
RowNormalizationStatus = Literal["normalized", "failed"]


def to_json_compatible(value: Any) -> Any:
    """Convert normalized Python values (Decimal, date) into JSON-safe strings."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return value


@dataclass(frozen=True)
class NormalizationOptions:
    """Explicit optional format disambiguation hints (never AI-guessed)."""

    date_format: str | None = None
    decimal_format: DecimalFormatHint = "auto"


@dataclass(frozen=True)
class NormalizedFieldResult:
    """Normalization outcome and provenance for one canonical field on one row."""

    canonical_field: str
    source_column: str | None
    raw_value: str | None
    normalized_value: Any
    status: NormalizationStatus
    error_code: str | None = None
    error_message: str | None = None
    applied_rule: str | None = None
    source_row_number: int | None = None

    @property
    def json_value(self) -> Any:
        return to_json_compatible(self.normalized_value)


@dataclass(frozen=True)
class NormalizedRowResult:
    """Complete normalization result for one source row with provenance & row hash."""

    source_row_number: int
    row_hash: str
    status: RowNormalizationStatus
    fields: dict[str, NormalizedFieldResult]
    normalized_payload: dict[str, Any]
    raw_payload: dict[str, str | None]
    unmapped_raw: dict[str, str | None]
    issues: list[NormalizedFieldResult] = field(default_factory=list)
