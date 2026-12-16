"""Common parsed-file data structures produced by CSV and XLSX parsers."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal

HeaderConfidence = Literal["high", "medium", "low", "none"]
ParsedFormat = Literal["csv", "xlsx"]


@dataclass(frozen=True)
class ParsedWorksheetInfo:
    """Metadata describing an Excel worksheet."""

    name: str
    index: int
    is_hidden: bool
    is_empty: bool


@dataclass(frozen=True)
class ParsedColumn:
    """Column metadata extracted from the selected header row."""

    position: int
    raw_name: str
    display_name: str
    is_blank_header: bool
    is_duplicate_header: bool
    sample_values: list[str | None] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedRow:
    """Single parsed data row preserving physical source-row number and raw values."""

    source_row_number: int
    cells: dict[str, str | None]
    raw_values: list[str | None]
    has_column_mismatch: bool = False


@dataclass(frozen=True)
class ParserWarning:
    """Non-fatal structural or encoding warning encountered during parsing."""

    code: str
    message: str
    source_row_number: int | None = None


@dataclass(frozen=True)
class HeaderDetectionResult:
    """Automatic or manual header-row selection with confidence metadata."""

    selected_row_number: int | None
    confidence: HeaderConfidence
    reason: str
    candidate_rows: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedFileResult:
    """Common representation emitted by both CSV and XLSX parsers."""

    file_id: uuid.UUID
    format: ParsedFormat
    encoding: str | None
    delimiter: str | None
    worksheets: list[ParsedWorksheetInfo]
    selected_worksheet: str | None
    header_detection: HeaderDetectionResult
    columns: list[ParsedColumn]
    preview_rows: list[ParsedRow]
    total_data_rows: int
    empty_row_count: int
    warnings: list[ParserWarning] = field(default_factory=list)
