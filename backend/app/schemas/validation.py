"""Pydantic v2 schemas for M03 WP-05 batch validation, records, and issues."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.financial_enums import ImportRecordStatus, ValidationSeverity
from app.services.normalization.models import DecimalFormatHint


class ValidateBatchRequest(BaseModel):
    """Optional normalization format hints applied across the batch during validation."""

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


class ValidationIssueResponse(BaseModel):
    """Serialized ValidationIssue belonging to an import batch/record."""

    id: uuid.UUID
    import_batch_id: uuid.UUID
    import_record_id: uuid.UUID | None = None
    severity: ValidationSeverity
    issue_code: str
    field_name: str | None = None
    message: str
    raw_value: str | None = None
    created_at: datetime


class ImportRecordResponse(BaseModel):
    """Serialized ImportRecord with normalized payload and validation issues."""

    id: uuid.UUID
    import_batch_id: uuid.UUID
    import_file_id: uuid.UUID
    row_number: int
    row_hash: str
    status: ImportRecordStatus
    conflict_reason: str | None = None
    raw_payload: dict[str, Any]
    normalized_payload: dict[str, Any] | None = None
    validation_issues: list[ValidationIssueResponse]
    created_at: datetime


class PaginatedImportRecordsResponse(BaseModel):
    """Paginated list of validated ImportRecord rows for a batch."""

    items: list[ImportRecordResponse]
    total: int
    limit: int
    offset: int


class PaginatedValidationIssuesResponse(BaseModel):
    """Paginated list of ValidationIssue rows for a batch."""

    items: list[ValidationIssueResponse]
    total: int
    limit: int
    offset: int
