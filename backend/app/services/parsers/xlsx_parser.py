"""Streaming read-only Excel (.xlsx) parser using openpyxl."""

from __future__ import annotations

import posixpath
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, BinaryIO

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from app.core.exceptions import BadRequestException
from app.services.parsers.models import (
    HeaderDetectionResult,
    ParsedColumn,
    ParsedFileResult,
    ParsedRow,
    ParsedWorksheetInfo,
    ParserWarning,
)

HeaderDetectorFn = Callable[
    [list[tuple[int, list[str | None]]]],
    HeaderDetectionResult,
]

_XML_INSPECT_MAX_BYTES = 100 * 1024 * 1024
_XML_CHUNK_SIZE = 64 * 1024
_XML_OVERLAP_BYTES = 16
_RELS_READ_MAX_BYTES = 2 * 1024 * 1024
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@dataclass(frozen=True)
class _XmlInspectionResult:
    has_merged_cells: bool = False
    has_formulas: bool = False
    relationship_unavailable: bool = False
    scan_truncated: bool = False


def _stringify_cell_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    text = str(value).strip()
    return text if text != "" else None


def _normalize_ooxml_target(target: str) -> str | None:
    cleaned = target.strip().replace("\\", "/")
    if not cleaned:
        return None
    if cleaned.startswith("/"):
        normalized = posixpath.normpath(cleaned.lstrip("/"))
    else:
        normalized = posixpath.normpath(posixpath.join("xl", cleaned))
    if normalized.startswith("../") or normalized == "..":
        return None
    return normalized


def _resolve_worksheet_xml_path(
    zf: zipfile.ZipFile,
    worksheet_name: str,
) -> str | None:
    """Resolve the selected worksheet's XML archive path via workbook.xml and .rels."""
    names = set(zf.namelist())
    if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
        return None

    try:
        with zf.open("xl/workbook.xml", "r") as wb_file:
            wb_xml = wb_file.read(_RELS_READ_MAX_BYTES + 1)
        if len(wb_xml) > _RELS_READ_MAX_BYTES:
            return None
        wb_root = ET.fromstring(wb_xml)
    except (ET.ParseError, OSError, zipfile.BadZipFile):
        return None

    rel_id: str | None = None
    for elem in wb_root.iter():
        if elem.tag.endswith("}sheet") or elem.tag == "sheet":
            if elem.attrib.get("name") == worksheet_name:
                rel_id = elem.attrib.get(f"{{{_REL_NS}}}id") or elem.attrib.get("r:id")
                break
    if not rel_id:
        return None

    try:
        with zf.open("xl/_rels/workbook.xml.rels", "r") as rels_file:
            rels_xml = rels_file.read(_RELS_READ_MAX_BYTES + 1)
        if len(rels_xml) > _RELS_READ_MAX_BYTES:
            return None
        rels_root = ET.fromstring(rels_xml)
    except (ET.ParseError, OSError, zipfile.BadZipFile):
        return None

    for elem in rels_root.iter():
        if elem.tag.endswith("}Relationship") or elem.tag == "Relationship":
            if elem.attrib.get("Id") == rel_id:
                target = elem.attrib.get("Target", "")
                normalized = _normalize_ooxml_target(target)
                if normalized and normalized in names:
                    return normalized
                return None
    return None


def _inspect_sheet_xml_markers(
    stream: BinaryIO,
    worksheet_name: str,
    *,
    max_inspect_bytes: int = _XML_INSPECT_MAX_BYTES,
    chunk_size: int = _XML_CHUNK_SIZE,
) -> _XmlInspectionResult:
    """Bounded chunked scan of resolved worksheet XML for <mergeCells and <f> tags."""
    has_merged_cells = False
    has_formulas = False
    scan_truncated = False

    try:
        stream.seek(0)
        with zipfile.ZipFile(stream, mode="r") as zf:
            target_name = _resolve_worksheet_xml_path(zf, worksheet_name)
            if target_name is None:
                return _XmlInspectionResult(relationship_unavailable=True)

            bytes_scanned = 0
            overlap = b""
            with zf.open(target_name, "r") as sheet_xml:
                while True:
                    remaining = max_inspect_bytes - bytes_scanned
                    if remaining <= 0:
                        if sheet_xml.read(1):
                            scan_truncated = True
                        break

                    chunk = sheet_xml.read(min(chunk_size, remaining))
                    if not chunk:
                        break
                    bytes_scanned += len(chunk)

                    window = overlap + chunk
                    if not has_merged_cells and b"<mergeCells" in window:
                        has_merged_cells = True
                    if not has_formulas and (b"<f>" in window or b"<f " in window):
                        has_formulas = True

                    if has_merged_cells and has_formulas:
                        break

                    overlap = window[-_XML_OVERLAP_BYTES:]
    except Exception:
        return _XmlInspectionResult(relationship_unavailable=True)
    finally:
        stream.seek(0)

    return _XmlInspectionResult(
        has_merged_cells=has_merged_cells,
        has_formulas=has_formulas,
        relationship_unavailable=False,
        scan_truncated=scan_truncated,
    )


def _trim_trailing_none(values: list[str | None]) -> list[str | None]:
    end = len(values)
    while end > 0 and values[end - 1] is None:
        end -= 1
    return values[:end]


def _build_columns(
    header_values: list[str | None],
    warnings: list[ParserWarning],
    header_row_number: int,
) -> list[ParsedColumn]:
    seen: dict[str, int] = {}
    columns: list[ParsedColumn] = []
    for idx, raw in enumerate(header_values):
        raw_str = (raw or "").strip()
        is_blank = raw_str == ""
        base_name = f"Column {idx + 1}" if is_blank else raw_str
        count = seen.get(base_name, 0) + 1
        seen[base_name] = count
        is_dup = count > 1
        display_name = f"{base_name} ({count})" if is_dup else base_name
        if is_blank:
            warnings.append(
                ParserWarning(
                    code="BLANK_HEADER",
                    message=f"Column {idx + 1} has a blank header; assigned '{display_name}'.",
                    source_row_number=header_row_number,
                )
            )
        if is_dup:
            warnings.append(
                ParserWarning(
                    code="DUPLICATE_HEADER",
                    message=f"Duplicate header '{base_name}' disambiguated as '{display_name}'.",
                    source_row_number=header_row_number,
                )
            )
        columns.append(
            ParsedColumn(
                position=idx,
                raw_name=raw_str,
                display_name=display_name,
                is_blank_header=is_blank,
                is_duplicate_header=is_dup,
            )
        )
    return columns


def parse_xlsx_stream(
    stream: BinaryIO,
    *,
    file_id: uuid.UUID,
    worksheet_name: str | None = None,
    header_row_number: int | None = None,
    header_detector: HeaderDetectorFn | None = None,
    header_scan_rows: int = 25,
    max_parse_rows: int = 100_000,
    max_preview_rows: int = 50,
    max_columns: int = 200,
) -> ParsedFileResult:
    """Parse an Excel (.xlsx) stream in read_only + data_only mode."""
    if header_row_number is not None and header_row_number < 1:
        raise BadRequestException(
            "header_row_number must be >= 1.",
            code="INVALID_HEADER_ROW",
        )

    stream.seek(0)
    try:
        workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except (
        InvalidFileException,
        zipfile.BadZipFile,
        ET.ParseError,
        KeyError,
        OSError,
        ValueError,
    ) as exc:
        raise BadRequestException(
            "Corrupted or unreadable Excel (.xlsx) workbook.",
            code="MALFORMED_FILE",
        ) from exc

    warnings: list[ParserWarning] = []
    try:
        sheet_names = list(workbook.sheetnames)
        if not sheet_names:
            raise BadRequestException(
                "Excel workbook contains no worksheets.",
                code="EMPTY_FILE",
            )

        worksheets_info: list[ParsedWorksheetInfo] = []
        for idx, name in enumerate(sheet_names):
            ws = workbook[name]
            is_hidden = ws.sheet_state != "visible"
            has_any_cell = False
            for row_idx, row in enumerate(ws.iter_rows(values_only=True, max_col=max_columns), start=1):
                if any(_stringify_cell_value(v) is not None for v in row):
                    has_any_cell = True
                    break
                if row_idx >= 25:
                    break
            worksheets_info.append(
                ParsedWorksheetInfo(
                    name=name,
                    index=idx,
                    is_hidden=is_hidden,
                    is_empty=not has_any_cell,
                )
            )

        selected_info: ParsedWorksheetInfo | None = None
        if worksheet_name is not None:
            selected_info = next(
                (w for w in worksheets_info if w.name == worksheet_name),
                None,
            )
            if selected_info is None:
                raise BadRequestException(
                    f"Worksheet '{worksheet_name}' was not found in workbook.",
                    code="WORKSHEET_NOT_FOUND",
                )
        else:
            selected_info = next(
                (w for w in worksheets_info if not w.is_hidden and not w.is_empty),
                None,
            ) or next((w for w in worksheets_info if not w.is_empty), worksheets_info[0])

        if selected_info.is_hidden:
            warnings.append(
                ParserWarning(
                    code="HIDDEN_WORKSHEET_SELECTED",
                    message=f"Selected worksheet '{selected_info.name}' is hidden in the workbook.",
                )
            )

        if selected_info.is_empty:
            warnings.append(
                ParserWarning(
                    code="EMPTY_WORKSHEET",
                    message=f"Worksheet '{selected_info.name}' contains no readable rows.",
                )
            )
            return ParsedFileResult(
                file_id=file_id,
                format="xlsx",
                encoding=None,
                delimiter=None,
                worksheets=worksheets_info,
                selected_worksheet=selected_info.name,
                header_detection=HeaderDetectionResult(
                    selected_row_number=None,
                    confidence="none",
                    reason="Selected worksheet is empty.",
                ),
                columns=[],
                preview_rows=[],
                total_data_rows=0,
                empty_row_count=0,
                warnings=warnings,
            )

        ws = workbook[selected_info.name]

        # Collect candidate rows for header detection
        candidate_rows: list[tuple[int, list[str | None]]] = []
        for row_idx, raw_row in enumerate(
            ws.iter_rows(values_only=True, max_col=max_columns),
            start=1,
        ):
            trimmed = _trim_trailing_none([_stringify_cell_value(v) for v in raw_row])
            if any(c is not None for c in trimmed):
                candidate_rows.append((row_idx, trimmed))
                if len(candidate_rows) >= header_scan_rows:
                    break

        if not candidate_rows:
            raise BadRequestException(
                f"Worksheet '{selected_info.name}' contains no readable rows.",
                code="EMPTY_FILE",
            )

        if header_row_number is not None:
            header_detection = HeaderDetectionResult(
                selected_row_number=header_row_number,
                confidence="high",
                reason="Header row selected manually by user.",
                candidate_rows=[r[0] for r in candidate_rows[:5]],
            )
        elif header_detector is not None:
            header_detection = header_detector(candidate_rows)
        else:
            header_detection = HeaderDetectionResult(
                selected_row_number=candidate_rows[0][0],
                confidence="medium",
                reason="Defaulted to first non-empty row.",
                candidate_rows=[r[0] for r in candidate_rows[:5]],
            )

        selected_header_row = header_detection.selected_row_number or candidate_rows[0][0]

        columns: list[ParsedColumn] = []
        preview_rows: list[ParsedRow] = []
        total_data_rows = 0
        empty_row_count = 0
        header_found = False

        for row_idx, raw_row in enumerate(
            ws.iter_rows(values_only=True, max_col=max_columns + 1),
            start=1,
        ):
            if len(raw_row) > max_columns:
                warnings.append(
                    ParserWarning(
                        code="COLUMN_LIMIT_TRUNCATED",
                        message=f"Row exceeds {max_columns} columns; extra columns were truncated.",
                        source_row_number=row_idx,
                    )
                )
                raw_row = raw_row[:max_columns]

            norm_row = [_stringify_cell_value(v) for v in raw_row]
            trimmed = _trim_trailing_none(norm_row)
            is_empty = not any(c is not None for c in trimmed)

            if not header_found:
                if row_idx < selected_header_row:
                    if is_empty:
                        empty_row_count += 1
                    continue
                if row_idx == selected_header_row:
                    if is_empty:
                        raise BadRequestException(
                            f"Selected header row {selected_header_row} is empty.",
                            code="EMPTY_HEADER_ROW",
                        )
                    columns = _build_columns(trimmed, warnings, row_idx)
                    header_found = True
                    continue

            if is_empty:
                empty_row_count += 1
                continue

            total_data_rows += 1
            if total_data_rows > max_parse_rows:
                warnings.append(
                    ParserWarning(
                        code="ROW_LIMIT_EXCEEDED",
                        message=f"Worksheet exceeds {max_parse_rows} data rows; preview/count stopped at limit.",
                        source_row_number=row_idx,
                    )
                )
                total_data_rows = max_parse_rows
                break

            has_mismatch = len(trimmed) > len(columns)
            if has_mismatch and len(preview_rows) < max_preview_rows:
                warnings.append(
                    ParserWarning(
                        code="INCONSISTENT_COLUMN_COUNT",
                        message=(
                            f"Row {row_idx} has {len(trimmed)} populated columns "
                            f"(header has {len(columns)})."
                        ),
                        source_row_number=row_idx,
                    )
                )

            if len(preview_rows) < max_preview_rows:
                padded = norm_row[: len(columns)] + [None] * max(0, len(columns) - len(norm_row))
                cells = {col.display_name: padded[col.position] for col in columns}
                preview_rows.append(
                    ParsedRow(
                        source_row_number=row_idx,
                        cells=cells,
                        raw_values=padded,
                        has_column_mismatch=has_mismatch,
                    )
                )
    finally:
        workbook.close()

    if not header_found:
        raise BadRequestException(
            f"Header row {selected_header_row} was not found in worksheet '{selected_info.name}'.",
            code="INVALID_HEADER_ROW",
        )

    if total_data_rows == 0:
        warnings.append(
            ParserWarning(
                code="NO_DATA_ROWS",
                message="Worksheet contains a header row but no data rows.",
                source_row_number=selected_header_row,
            )
        )

    # Bounded supplementary XML inspection via OOXML relationships
    xml_info = _inspect_sheet_xml_markers(stream, selected_info.name)
    if xml_info.relationship_unavailable:
        warnings.append(
            ParserWarning(
                code="WORKSHEET_METADATA_UNAVAILABLE",
                message="Could not resolve worksheet XML relationship metadata for supplementary merged-cell and formula inspection.",
            )
        )
    if xml_info.has_merged_cells:
        warnings.append(
            ParserWarning(
                code="MERGED_CELLS_DETECTED",
                message="Worksheet contains merged cells; merged regions may leave trailing cells blank.",
            )
        )
    if xml_info.has_formulas:
        warnings.append(
            ParserWarning(
                code="FORMULAS_DETECTED",
                message="Worksheet contains formula cells; cached values are read where available and uncached formulas appear blank.",
            )
        )
    if xml_info.scan_truncated:
        warnings.append(
            ParserWarning(
                code="WORKSHEET_METADATA_SCAN_LIMIT_REACHED",
                message="Worksheet XML exceeded the supplementary inspection byte limit before all merged-cell/formula markers could be checked.",
            )
        )

    enriched_columns = [
        ParsedColumn(
            position=col.position,
            raw_name=col.raw_name,
            display_name=col.display_name,
            is_blank_header=col.is_blank_header,
            is_duplicate_header=col.is_duplicate_header,
            sample_values=[r.raw_values[col.position] for r in preview_rows[:5]],
        )
        for col in columns
    ]

    return ParsedFileResult(
        file_id=file_id,
        format="xlsx",
        encoding=None,
        delimiter=None,
        worksheets=worksheets_info,
        selected_worksheet=selected_info.name,
        header_detection=header_detection,
        columns=enriched_columns,
        preview_rows=preview_rows,
        total_data_rows=total_data_rows,
        empty_row_count=empty_row_count,
        warnings=warnings,
    )


def iter_xlsx_rows(
    stream: BinaryIO,
    *,
    header_row_number: int,
    worksheet_name: str | None = None,
    max_parse_rows: int = 100_000,
    max_columns: int = 200,
) -> Iterator[ParsedRow]:
    """Stream all data rows from an XLSX worksheet in read_only mode."""
    if header_row_number < 1:
        raise BadRequestException("header_row_number must be >= 1.", code="INVALID_HEADER_ROW")

    stream.seek(0)
    try:
        workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except (
        InvalidFileException,
        zipfile.BadZipFile,
        ET.ParseError,
        KeyError,
        OSError,
        ValueError,
    ) as exc:
        raise BadRequestException(
            "Corrupted or unreadable Excel (.xlsx) workbook.",
            code="MALFORMED_FILE",
        ) from exc

    try:
        sheet_names = list(workbook.sheetnames)
        if not sheet_names:
            return
        target_name = worksheet_name
        if target_name is None:
            for name in sheet_names:
                ws_cand = workbook[name]
                if ws_cand.sheet_state == "visible":
                    target_name = name
                    break
            if target_name is None:
                target_name = sheet_names[0]
        elif target_name not in sheet_names:
            raise BadRequestException(
                f"Worksheet '{target_name}' was not found in workbook.",
                code="WORKSHEET_NOT_FOUND",
            )

        ws = workbook[target_name]
        columns: list[ParsedColumn] = []
        header_found = False
        yielded = 0

        for row_idx, raw_row in enumerate(
            ws.iter_rows(values_only=True, max_col=max_columns),
            start=1,
        ):
            norm_row = [_stringify_cell_value(v) for v in raw_row]
            trimmed = _trim_trailing_none(norm_row)
            is_empty = not any(c is not None for c in trimmed)

            if not header_found:
                if row_idx < header_row_number:
                    continue
                if is_empty:
                    raise BadRequestException(
                        f"Selected header row {header_row_number} is empty.",
                        code="EMPTY_HEADER_ROW",
                    )
                columns = _build_columns(trimmed, [], row_idx)
                header_found = True
                continue

            if is_empty:
                continue

            yielded += 1
            if yielded > max_parse_rows:
                break

            has_mismatch = len(trimmed) > len(columns)
            padded = norm_row[: len(columns)] + [None] * max(0, len(columns) - len(norm_row))
            cells = {col.display_name: padded[col.position] for col in columns}
            yield ParsedRow(
                source_row_number=row_idx,
                cells=cells,
                raw_values=padded,
                has_column_mismatch=has_mismatch,
            )
    finally:
        workbook.close()
