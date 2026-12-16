"""Pydantic v2 schemas for M03 WP-03 file parsing, header detection, and column mapping."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.financial_enums import FinancialDocumentType
from app.services.parsers.canonical_fields import ExpectedRawType, FieldLevel, RequiredMode
from app.services.parsers.mapping_engine import MatchMethod
from app.services.parsers.models import HeaderConfidence, ParsedFormat


class CanonicalFieldResponse(BaseModel):
    """Authoritative canonical field metadata for a document type."""

    name: str
    label: str
    level: FieldLevel
    required_mode: RequiredMode
    expected_type: ExpectedRawType
    description: str


class FileParseRequest(BaseModel):
    """Optional parameters for parsing or re-parsing an uploaded file."""

    model_config = ConfigDict(extra="forbid")

    worksheet_name: str | None = Field(default=None, max_length=255)
    header_row_number: int | None = Field(default=None, ge=1, le=1000)
    delimiter: Literal[",", ";", "\t"] | None = None


class ParsedWorksheetResponse(BaseModel):
    """Excel worksheet metadata."""

    name: str
    index: int
    is_hidden: bool
    is_empty: bool


class ParsedColumnResponse(BaseModel):
    """Source column metadata extracted from the selected header row."""

    position: int
    raw_name: str
    display_name: str
    is_blank_header: bool
    is_duplicate_header: bool
    sample_values: list[str | None]


class ParsedRowResponse(BaseModel):
    """Raw parsed preview row with physical 1-based source row number."""

    source_row_number: int
    cells: dict[str, str | None]
    raw_values: list[str | None]
    has_column_mismatch: bool


class ParserWarningResponse(BaseModel):
    """Non-fatal warning emitted during CSV/XLSX parsing."""

    code: str
    message: str
    source_row_number: int | None = None


class HeaderDetectionResponse(BaseModel):
    """Header row selection and confidence metadata."""

    selected_row_number: int | None
    confidence: HeaderConfidence
    reason: str
    candidate_rows: list[int]


class ColumnMappingSuggestionResponse(BaseModel):
    """Deterministic mapping suggestion for one source column."""

    source_column: str
    position: int
    suggested_canonical_field: str | None = None
    confidence: float
    match_method: MatchMethod
    requires_confirmation: bool
    candidate_fields: list[str]


class MappingTemplateSummaryResponse(BaseModel):
    """Reusable workspace mapping template."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    document_type: FinancialDocumentType
    name: str
    is_default: bool
    header_row_number: int
    worksheet_name: str | None = None
    delimiter: str | None = None
    field_mappings: dict[str, str]
    source_columns_signature: list[str]
    created_at: datetime
    updated_at: datetime


class MatchingTemplateCandidateResponse(BaseModel):
    """Saved template ranked by structural column similarity."""

    template: MappingTemplateSummaryResponse
    similarity_score: float
    matched_source_columns: int
    total_template_columns: int
    is_exact_structure_match: bool


class SavedFileMappingResponse(BaseModel):
    """Confirmed mapping linked to an ImportFile."""

    id: uuid.UUID
    file_id: uuid.UUID
    document_type: FinancialDocumentType
    is_template: bool
    template_name: str | None = None
    is_default: bool
    worksheet_name: str | None = None
    header_row_number: int
    delimiter: str | None = None
    field_mappings: dict[str, str]
    unmapped_columns: list[str]
    updated_at: datetime


class ParsedFilePreviewResponse(BaseModel):
    """Full parsed preview, mapping suggestions, and matching templates for one file."""

    file_id: uuid.UUID
    import_batch_id: uuid.UUID
    original_filename: str
    document_type: FinancialDocumentType
    format: ParsedFormat
    encoding: str | None = None
    delimiter: str | None = None
    worksheets: list[ParsedWorksheetResponse]
    selected_worksheet: str | None = None
    header_detection: HeaderDetectionResponse
    columns: list[ParsedColumnResponse]
    preview_rows: list[ParsedRowResponse]
    total_data_rows: int
    empty_row_count: int
    warnings: list[ParserWarningResponse]
    canonical_fields: list[CanonicalFieldResponse]
    suggestions: list[ColumnMappingSuggestionResponse]
    matching_templates: list[MatchingTemplateCandidateResponse]
    saved_mapping: SavedFileMappingResponse | None = None


class SaveFileMappingRequest(BaseModel):
    """Save a file-specific mapping and/or create a reusable template."""

    model_config = ConfigDict(extra="forbid")

    column_mapping_id: uuid.UUID | None = None
    save_as_template_name: str | None = Field(default=None, max_length=120)
    is_default: bool = False
    worksheet_name: str | None = Field(default=None, max_length=255)
    header_row_number: int = Field(..., ge=1, le=1000)
    delimiter: Literal[",", ";", "\t"] | None = None
    field_mappings: dict[str, str]

    @field_validator("save_as_template_name")
    @classmethod
    def normalize_template_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Template name must not be empty or whitespace.")
        return stripped


class UpdateMappingTemplateRequest(BaseModel):
    """Update an existing reusable mapping template."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_default: bool | None = None
    field_mappings: dict[str, str] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Template name must not be empty.")
        return stripped


class PaginatedMappingTemplatesResponse(BaseModel):
    """Paginated list of reusable workspace mapping templates."""

    items: list[MappingTemplateSummaryResponse]
    total: int
    limit: int
    offset: int
