"""Pydantic v2 schemas for M03 WP-04 bounded normalization previews."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.financial_enums import FinancialDocumentType
from app.services.normalization.models import (
    DecimalFormatHint,
    NormalizationStatus,
    RowNormalizationStatus,
)


class NormalizePreviewRequest(BaseModel):
    """Optional format hints for disambiguating dates and decimal separators."""

    model_config = ConfigDict(extra="forbid")

    date_format: str | None = Field(default=None, max_length=32)
    decimal_format: DecimalFormatHint = "auto"

    @field_validator("date_format")
    @classmethod
    def normalize_date_format(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class NormalizedFieldPreviewResponse(BaseModel):
    """Normalized value, raw provenance, and any ambiguity/error for one field."""

    canonical_field: str
    source_column: str | None = None
    raw_value: str | None = None
    normalized_value: Any = None
    status: NormalizationStatus
    error_code: str | None = None
    error_message: str | None = None
    applied_rule: str | None = None


class NormalizedRowPreviewResponse(BaseModel):
    """Normalized preview row with physical source row number and content hash."""

    source_row_number: int
    row_hash: str
    status: RowNormalizationStatus
    fields: list[NormalizedFieldPreviewResponse]
    unmapped_raw: dict[str, str | None]
    issue_count: int


class NormalizedFilePreviewResponse(BaseModel):
    """Bounded normalization preview for an already-mapped ImportFile."""

    file_id: uuid.UUID
    import_batch_id: uuid.UUID
    document_type: FinancialDocumentType
    date_format: str | None = None
    decimal_format: DecimalFormatHint
    total_preview_rows: int
    normalized_row_count: int
    failed_row_count: int
    field_issue_count: int
    mapped_fields: list[str]
    rows: list[NormalizedRowPreviewResponse]
