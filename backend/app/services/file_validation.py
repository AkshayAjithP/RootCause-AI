"""Streaming upload validation for CSV and Excel (.xlsx) financial files."""

from __future__ import annotations

import codecs
import csv
import hashlib
import re
import tempfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import BinaryIO

from fastapi import UploadFile, status

from app.core.exceptions import AppException, BadRequestException

_CHUNK_SIZE = 64 * 1024
_SPOOL_MAX_BYTES = 2 * 1024 * 1024
_MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
_MAX_XLSX_ENTRIES = 500

_CSV_MIME_TYPES = frozenset(
    {
        "text/csv",
        "application/csv",
        "text/plain",
        "application/vnd.ms-excel",
        "application/octet-stream",
    }
)
_XLSX_MIME_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    }
)

_CANONICAL_MIME_BY_EXT = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_UNSAFE_FILENAME_CHARS = re.compile(r"[^\w.\- ()]")
_DISALLOWED_MAGIC_PREFIXES = (
    b"\x89PNG\r\n\x1a\n",
    b"%PDF-",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"MZ",
    b"\x7fELF",
)


@dataclass
class ValidatedUploadFile:
    """Validated, hashed upload held in a spooled temporary stream."""

    original_filename: str
    extension: str
    canonical_content_type: str
    file_size_bytes: int
    file_hash: str
    stream: BinaryIO

    def close(self) -> None:
        try:
            self.stream.close()
        except Exception:
            pass


def sanitize_filename(raw_filename: str | None, *, expected_ext: str) -> str:
    """Sanitize a user-supplied filename for safe metadata display."""
    raw = (raw_filename or "").replace("\x00", "").strip()
    # Strip both POSIX and Windows directory prefixes
    basename = PurePosixPath(raw).name
    basename = PureWindowsPath(basename).name
    basename = "".join(ch for ch in basename if ord(ch) >= 32)
    basename = _UNSAFE_FILENAME_CHARS.sub("_", basename).lstrip(".")
    if not basename:
        return f"upload.{expected_ext}"

    suffix = f".{expected_ext}"
    if not basename.lower().endswith(suffix):
        stem = basename[: max(1, 255 - len(suffix))]
        return f"{stem}{suffix}"

    if len(basename) > 255:
        stem_max = 255 - len(suffix)
        stem = basename[: -len(suffix)][:stem_max] or "upload"
        return f"{stem}{suffix}"
    return basename


def _extract_extension(raw_filename: str | None) -> str:
    raw = (raw_filename or "").strip()
    if not raw or "." not in raw:
        raise BadRequestException(
            "Uploaded file must have a .csv or .xlsx extension.",
            code="UNSUPPORTED_FILE_TYPE",
        )
    ext = raw.rsplit(".", 1)[-1].lower()
    if ext == "xls":
        raise BadRequestException(
            "Legacy .xls files are not supported. Please upload .xlsx or .csv.",
            code="UNSUPPORTED_FILE_TYPE",
        )
    if ext not in ("csv", "xlsx"):
        raise BadRequestException(
            f"Unsupported file extension '.{ext}'. Only .csv and .xlsx files are supported.",
            code="UNSUPPORTED_FILE_TYPE",
        )
    return ext


def _validate_mime_type(content_type: str | None, *, ext: str) -> None:
    normalized = (content_type or "").split(";", 1)[0].strip().lower()
    if not normalized:
        return
    allowed = _CSV_MIME_TYPES if ext == "csv" else _XLSX_MIME_TYPES
    if normalized not in allowed:
        raise BadRequestException(
            f"Unsupported MIME type '{normalized}' for .{ext} file.",
            code="UNSUPPORTED_MIME_TYPE",
        )


def _iter_decoded_lines(stream: BinaryIO, *, encoding: str) -> Iterator[str]:
    """Yield decoded text lines incrementally in 64 KB chunks without loading the file."""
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


def _validate_csv_with_encoding(stream: BinaryIO, *, encoding: str) -> bool:
    """Validate CSV text and syntax incrementally; return True if any non-empty row exists."""
    stream.seek(0)
    has_non_empty_row = False
    reader = csv.reader(_iter_decoded_lines(stream, encoding=encoding))
    try:
        for row in reader:
            if not has_non_empty_row and any(cell.strip() for cell in row):
                has_non_empty_row = True
    except csv.Error as exc:
        raise BadRequestException(
            "Invalid CSV file: malformed CSV syntax.",
            code="MALFORMED_FILE",
        ) from exc
    return has_non_empty_row


def _validate_csv_stream(stream: BinaryIO) -> None:
    try:
        stream.seek(0)
        sample = stream.read(_CHUNK_SIZE)
        if b"\x00" in sample:
            raise BadRequestException(
                "Invalid CSV file: binary null bytes detected.",
                code="MALFORMED_FILE",
            )
        if sample.startswith(_DISALLOWED_MAGIC_PREFIXES) or sample.startswith(b"PK\x03\x04"):
            raise BadRequestException(
                "File contents do not match a valid CSV text file.",
                code="MALFORMED_FILE",
            )

        has_non_empty_row: bool | None = None
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                has_non_empty_row = _validate_csv_with_encoding(stream, encoding=encoding)
                break
            except UnicodeDecodeError:
                continue

        if has_non_empty_row is None:
            raise BadRequestException(
                "Invalid CSV file: unsupported character encoding.",
                code="MALFORMED_FILE",
            )

        if not has_non_empty_row:
            raise BadRequestException(
                "CSV file contains no readable rows.",
                code="EMPTY_FILE",
            )
    finally:
        stream.seek(0)


def _validate_xlsx_stream(stream: BinaryIO) -> None:
    stream.seek(0)
    magic = stream.read(4)
    if magic != b"PK\x03\x04":
        raise BadRequestException(
            "File contents do not match a valid Excel (.xlsx) workbook.",
            code="MALFORMED_FILE",
        )

    stream.seek(0)
    try:
        with zipfile.ZipFile(stream, mode="r") as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_XLSX_ENTRIES:
                raise BadRequestException(
                    "Excel workbook exceeds permitted internal archive entry count.",
                    code="MALFORMED_FILE",
                )
            total_uncompressed = sum(max(0, info.file_size) for info in infos)
            if total_uncompressed > _MAX_XLSX_UNCOMPRESSED_BYTES:
                raise BadRequestException(
                    "Excel workbook uncompressed content exceeds safety limits.",
                    code="MALFORMED_FILE",
                )
            names = {info.filename for info in infos}
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise BadRequestException(
                    "Invalid Excel (.xlsx) file: missing required OOXML workbook structure.",
                    code="MALFORMED_FILE",
                )
    except zipfile.BadZipFile as exc:
        raise BadRequestException(
            "Invalid Excel (.xlsx) file: corrupted archive.",
            code="MALFORMED_FILE",
        ) from exc


async def read_and_validate_upload(
    upload: UploadFile,
    *,
    max_file_size: int,
    remaining_batch_budget: int,
) -> ValidatedUploadFile:
    """Stream an UploadFile, enforce size limits, hash SHA-256, and validate format."""
    ext = _extract_extension(upload.filename)
    _validate_mime_type(upload.content_type, ext=ext)
    safe_name = sanitize_filename(upload.filename, expected_ext=ext)

    spool: BinaryIO = tempfile.SpooledTemporaryFile(max_size=_SPOOL_MAX_BYTES, mode="w+b")
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        while True:
            chunk = await upload.read(_CHUNK_SIZE)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_file_size:
                raise AppException(
                    f"File '{safe_name}' exceeds maximum allowed size of {max_file_size} bytes.",
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    code="FILE_TOO_LARGE",
                )
            if total_bytes > remaining_batch_budget:
                raise AppException(
                    "Combined upload batch size exceeds the maximum allowed limit.",
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    code="BATCH_SIZE_EXCEEDED",
                )
            hasher.update(chunk)
            spool.write(chunk)

        if total_bytes == 0:
            raise BadRequestException(
                f"File '{safe_name}' is empty.",
                code="EMPTY_FILE",
            )

        if ext == "csv":
            _validate_csv_stream(spool)
        else:
            _validate_xlsx_stream(spool)

        spool.seek(0)
        return ValidatedUploadFile(
            original_filename=safe_name,
            extension=ext,
            canonical_content_type=_CANONICAL_MIME_BY_EXT[ext],
            file_size_bytes=total_bytes,
            file_hash=hasher.hexdigest(),
            stream=spool,
        )
    except Exception:
        spool.close()
        raise
