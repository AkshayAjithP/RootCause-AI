"""Bounded-memory CSV parser with physical source-line tracking."""

from __future__ import annotations

import codecs
import csv
import uuid
from collections.abc import Callable, Iterator
from typing import BinaryIO

from app.core.exceptions import BadRequestException
from app.services.parsers.models import (
    HeaderDetectionResult,
    ParsedColumn,
    ParsedFileResult,
    ParsedRow,
    ParserWarning,
)

_CHUNK_SIZE = 64 * 1024
_CANDIDATE_DELIMITERS = (",", ";", "\t")
_CANDIDATE_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")

HeaderDetectorFn = Callable[
    [list[tuple[int, list[str | None]]]],
    HeaderDetectionResult,
]


def _iter_decoded_lines(stream: BinaryIO, *, encoding: str) -> Iterator[str]:
    """Yield physical text lines incrementally in 64 KB chunks."""
    decoder = codecs.getincrementaldecoder(encoding)("strict")
    pending = ""
    while True:
        chunk = stream.read(_CHUNK_SIZE)
        if not chunk:
            pending += decoder.decode(b"", final=True)
            if pending:
                yield pending
            break
        if b"\x00" in chunk:
            raise BadRequestException(
                "Invalid CSV file: binary null bytes detected.",
                code="MALFORMED_FILE",
            )
        text = pending + decoder.decode(chunk, final=False)
        lines = text.splitlines(keepends=True)
        if lines and (
            not lines[-1].endswith(("\n", "\r")) or lines[-1].endswith("\r")
        ):
            pending = lines.pop()
        else:
            pending = ""
        yield from lines


def _detect_encoding(stream: BinaryIO) -> str:
    stream.seek(0)
    sample = stream.read(_CHUNK_SIZE)
    if b"\x00" in sample:
        raise BadRequestException(
            "Invalid CSV file: binary null bytes detected.",
            code="MALFORMED_FILE",
        )
    if not sample:
        raise BadRequestException("CSV file is empty.", code="EMPTY_FILE")

    for encoding in _CANDIDATE_ENCODINGS:
        # Probe incrementally on full stream only if sample passes; try sample first
        try:
            # Trim incomplete trailing UTF-8 bytes from the 64KB sample via incremental decoder
            dec = codecs.getincrementaldecoder(encoding)("strict")
            dec.decode(sample, final=len(sample) < _CHUNK_SIZE)
            return encoding
        except UnicodeDecodeError:
            continue

    raise BadRequestException(
        "Invalid CSV file: unsupported character encoding.",
        code="MALFORMED_FILE",
    )


def _detect_delimiter(sample_lines: list[str]) -> str:
    if not sample_lines:
        return ","
    best_delim = ","
    best_score = -1.0
    for delim in _CANDIDATE_DELIMITERS:
        counts: list[int] = []
        try:
            for row in csv.reader(sample_lines, delimiter=delim):
                if any(c.strip() for c in row):
                    counts.append(len(row))
        except csv.Error:
            continue
        if not counts:
            continue
        max_cols = max(counts)
        if max_cols <= 1:
            continue
        consistent = sum(1 for c in counts if c == counts[0]) / len(counts)
        score = consistent * 10.0 + min(max_cols, 50) * 0.1
        if score > best_score:
            best_score = score
            best_delim = delim
    return best_delim


def _normalize_cell(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped != "" else None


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


def parse_csv_stream(
    stream: BinaryIO,
    *,
    file_id: uuid.UUID,
    delimiter: str | None = None,
    header_row_number: int | None = None,
    header_detector: HeaderDetectorFn | None = None,
    header_scan_rows: int = 25,
    max_parse_rows: int = 100_000,
    max_preview_rows: int = 50,
    max_columns: int = 200,
) -> ParsedFileResult:
    """Parse a CSV stream into a common ParsedFileResult using bounded memory."""
    if delimiter is not None and delimiter not in _CANDIDATE_DELIMITERS:
        raise BadRequestException(
            "Unsupported CSV delimiter. Allowed values: ',', ';', or '\\t'.",
            code="INVALID_DELIMITER",
        )
    if header_row_number is not None and header_row_number < 1:
        raise BadRequestException(
            "header_row_number must be >= 1.",
            code="INVALID_HEADER_ROW",
        )

    encoding = _detect_encoding(stream)
    warnings: list[ParserWarning] = []

    # First pass (bounded): collect up to header_scan_rows non-empty records for delimiter/header detection
    stream.seek(0)
    try:
        sample_lines: list[str] = []
        for idx, line in enumerate(_iter_decoded_lines(stream, encoding=encoding)):
            sample_lines.append(line)
            if idx >= header_scan_rows * 3:
                break
    except UnicodeDecodeError:
        encoding = "cp1252"
        stream.seek(0)
        sample_lines = []
        for idx, line in enumerate(_iter_decoded_lines(stream, encoding=encoding)):
            sample_lines.append(line)
            if idx >= header_scan_rows * 3:
                break

    if not sample_lines:
        raise BadRequestException("CSV file is empty.", code="EMPTY_FILE")

    chosen_delim = delimiter or _detect_delimiter(sample_lines)

    # Extract candidate rows with physical start line via csv.reader.line_num
    candidate_records: list[tuple[int, list[str | None]]] = []
    sample_reader = csv.reader(sample_lines, delimiter=chosen_delim)
    prev_line_num = 0
    try:
        for row in sample_reader:
            start_line = prev_line_num + 1
            prev_line_num = sample_reader.line_num
            norm = [_normalize_cell(c) for c in row]
            if any(c is not None for c in norm):
                candidate_records.append((start_line, norm[:max_columns]))
                if len(candidate_records) >= header_scan_rows:
                    break
    except csv.Error as exc:
        raise BadRequestException(
            "Malformed CSV syntax.",
            code="MALFORMED_FILE",
        ) from exc

    if not candidate_records:
        raise BadRequestException("CSV file contains no readable rows.", code="EMPTY_FILE")

    if header_row_number is not None:
        header_detection = HeaderDetectionResult(
            selected_row_number=header_row_number,
            confidence="high",
            reason="Header row selected manually by user.",
            candidate_rows=[r[0] for r in candidate_records[:5]],
        )
    elif header_detector is not None:
        header_detection = header_detector(candidate_records)
    else:
        header_detection = HeaderDetectionResult(
            selected_row_number=candidate_records[0][0],
            confidence="medium",
            reason="Defaulted to first non-empty row.",
            candidate_rows=[r[0] for r in candidate_records[:5]],
        )

    selected_header_line = header_detection.selected_row_number or candidate_records[0][0]

    # Full streaming pass using csv.reader.line_num for physical source-row tracking
    stream.seek(0)
    reader = csv.reader(
        _iter_decoded_lines(stream, encoding=encoding),
        delimiter=chosen_delim,
    )

    columns: list[ParsedColumn] = []
    preview_rows: list[ParsedRow] = []
    total_data_rows = 0
    empty_row_count = 0
    prev_end_line = 0
    header_found = False

    try:
        for raw_row in reader:
            start_line = prev_end_line + 1
            prev_end_line = reader.line_num

            if len(raw_row) > max_columns:
                warnings.append(
                    ParserWarning(
                        code="COLUMN_LIMIT_TRUNCATED",
                        message=f"Row exceeds {max_columns} columns; extra columns were truncated.",
                        source_row_number=start_line,
                    )
                )
                raw_row = raw_row[:max_columns]

            norm_row = [_normalize_cell(c) for c in raw_row]
            is_empty = not any(c is not None for c in norm_row)

            if not header_found:
                if start_line < selected_header_line:
                    if is_empty:
                        empty_row_count += 1
                    continue
                if start_line == selected_header_line:
                    if is_empty:
                        raise BadRequestException(
                            f"Selected header row {selected_header_line} is empty.",
                            code="EMPTY_HEADER_ROW",
                        )
                    columns = _build_columns(norm_row, warnings, start_line)
                    header_found = True
                    continue
                # Selected header line fell inside a multi-line quoted record
                columns = _build_columns(norm_row, warnings, start_line)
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
                        message=f"File exceeds {max_parse_rows} data rows; preview/count stopped at limit.",
                        source_row_number=start_line,
                    )
                )
                total_data_rows = max_parse_rows
                break

            has_mismatch = len(norm_row) != len(columns)
            if has_mismatch and len(preview_rows) < max_preview_rows:
                warnings.append(
                    ParserWarning(
                        code="INCONSISTENT_COLUMN_COUNT",
                        message=(
                            f"Row {start_line} has {len(norm_row)} columns "
                            f"(expected {len(columns)})."
                        ),
                        source_row_number=start_line,
                    )
                )

            if len(preview_rows) < max_preview_rows:
                padded = norm_row + [None] * max(0, len(columns) - len(norm_row))
                cells = {
                    col.display_name: padded[col.position]
                    for col in columns
                }
                preview_rows.append(
                    ParsedRow(
                        source_row_number=start_line,
                        cells=cells,
                        raw_values=padded[: len(columns)],
                        has_column_mismatch=has_mismatch,
                    )
                )
    except UnicodeDecodeError as exc:
        raise BadRequestException(
            "Invalid CSV file: encoding error encountered while streaming.",
            code="MALFORMED_FILE",
        ) from exc
    except csv.Error as exc:
        raise BadRequestException(
            "Invalid CSV file: malformed CSV syntax.",
            code="MALFORMED_FILE",
        ) from exc
    finally:
        stream.seek(0)

    if not header_found:
        raise BadRequestException(
            f"Header row {selected_header_line} was not found in CSV file.",
            code="INVALID_HEADER_ROW",
        )

    if total_data_rows == 0:
        warnings.append(
            ParserWarning(
                code="NO_DATA_ROWS",
                message="File contains a header row but no data rows.",
                source_row_number=selected_header_line,
            )
        )

    # Populate per-column sample values from preview_rows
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
        format="csv",
        encoding=encoding,
        delimiter=chosen_delim,
        worksheets=[],
        selected_worksheet=None,
        header_detection=header_detection,
        columns=enriched_columns,
        preview_rows=preview_rows,
        total_data_rows=total_data_rows,
        empty_row_count=empty_row_count,
        warnings=warnings,
    )


def iter_csv_rows(
    stream: BinaryIO,
    *,
    header_row_number: int,
    delimiter: str | None = None,
    max_parse_rows: int = 100_000,
    max_columns: int = 200,
) -> Iterator[ParsedRow]:
    """Stream all data rows from a CSV file in bounded memory using saved header config."""
    if delimiter is not None and delimiter not in _CANDIDATE_DELIMITERS:
        raise BadRequestException(
            "Unsupported CSV delimiter. Allowed values: ',', ';', or '\\t'.",
            code="INVALID_DELIMITER",
        )
    if header_row_number < 1:
        raise BadRequestException("header_row_number must be >= 1.", code="INVALID_HEADER_ROW")

    encoding = _detect_encoding(stream)
    chosen_delim = delimiter
    if chosen_delim is None:
        stream.seek(0)
        sample_lines: list[str] = []
        for idx, line in enumerate(_iter_decoded_lines(stream, encoding=encoding)):
            sample_lines.append(line)
            if idx >= 75:
                break
        chosen_delim = _detect_delimiter(sample_lines)

    stream.seek(0)
    reader = csv.reader(
        _iter_decoded_lines(stream, encoding=encoding),
        delimiter=chosen_delim,
    )
    columns: list[ParsedColumn] = []
    prev_end_line = 0
    header_found = False
    yielded = 0

    try:
        for raw_row in reader:
            start_line = prev_end_line + 1
            prev_end_line = reader.line_num
            if len(raw_row) > max_columns:
                raw_row = raw_row[:max_columns]
            norm_row = [_normalize_cell(c) for c in raw_row]
            is_empty = not any(c is not None for c in norm_row)

            if not header_found:
                if start_line < header_row_number:
                    continue
                if is_empty:
                    raise BadRequestException(
                        f"Selected header row {header_row_number} is empty.",
                        code="EMPTY_HEADER_ROW",
                    )
                columns = _build_columns(norm_row, [], start_line)
                header_found = True
                continue

            if is_empty:
                continue

            yielded += 1
            if yielded > max_parse_rows:
                break

            has_mismatch = len(norm_row) != len(columns)
            padded = norm_row + [None] * max(0, len(columns) - len(norm_row))
            cells = {col.display_name: padded[col.position] for col in columns}
            yield ParsedRow(
                source_row_number=start_line,
                cells=cells,
                raw_values=padded[: len(columns)],
                has_column_mismatch=has_mismatch,
            )
    finally:
        stream.seek(0)
