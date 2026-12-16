"""Data structures for deterministic financial validation results and issues."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.financial_enums import ImportRecordStatus, ValidationSeverity


@dataclass(frozen=True)
class ValidationIssueDraft:
    """In-memory validation error or warning prior to ValidationIssue persistence."""

    severity: ValidationSeverity
    issue_code: str
    field_name: str | None
    message: str
    raw_value: str | None = None


@dataclass(frozen=True)
class RowValidationResult:
    """Complete validation outcome for one normalized source row."""

    source_row_number: int
    row_hash: str
    status: ImportRecordStatus
    conflict_reason: str | None = None
    issues: list[ValidationIssueDraft] = field(default_factory=list)
