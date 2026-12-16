"""Service layer for bounded on-demand normalization previews (WP-04)."""

from __future__ import annotations

import itertools
import uuid

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.storage import FileStorageBackend, StorageError, get_file_storage
from app.repositories.mapping_repo import MappingRepository
from app.schemas.normalization import (
    NormalizedFieldPreviewResponse,
    NormalizedFilePreviewResponse,
    NormalizedRowPreviewResponse,
)
from app.services.normalization.engine import normalize_rows
from app.services.normalization.models import DecimalFormatHint, NormalizationOptions
from app.services.parsers.csv_parser import iter_csv_rows
from app.services.parsers.xlsx_parser import iter_xlsx_rows


class NormalizationService:
    """Streams stored files through the pure NormalizationEngine for bounded previews."""

    def __init__(
        self,
        *,
        mapping_repo: MappingRepository | None = None,
        storage: FileStorageBackend | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.mapping_repo = mapping_repo or MappingRepository()
        self.settings = settings or get_settings()
        self._storage = storage

    def _get_storage(self) -> FileStorageBackend:
        return self._storage if self._storage is not None else get_file_storage(self.settings)

    def normalize_file_preview(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
        date_format: str | None = None,
        decimal_format: DecimalFormatHint = "auto",
    ) -> NormalizedFilePreviewResponse:
        import_file = self.mapping_repo.get_file_with_batch(
            db,
            workspace_id=workspace_id,
            file_id=file_id,
        )
        if import_file is None:
            raise NotFoundException(
                "Import file not found.",
                code="IMPORT_FILE_NOT_FOUND",
            )

        if import_file.column_mapping_id is None:
            raise BadRequestException(
                "Save a column mapping for this file before running normalization preview.",
                code="FILE_NOT_MAPPED",
            )

        mapping = self.mapping_repo.get_mapping_for_workspace(
            db,
            workspace_id=workspace_id,
            mapping_id=import_file.column_mapping_id,
        )
        if mapping is None:
            raise NotFoundException(
                "Linked column mapping was not found.",
                code="MAPPING_NOT_FOUND",
            )

        mapping_json = mapping.mapping_json or {}
        field_mappings: dict[str, str] = dict(mapping_json.get("field_mappings") or {})
        header_row_number = int(mapping_json.get("header_row_number") or 1)
        worksheet_name = mapping_json.get("worksheet_name")
        delimiter = mapping_json.get("delimiter")
        document_type = import_file.import_batch.document_type

        storage = self._get_storage()
        try:
            stream = storage.open_file(import_file.storage_key)
        except StorageError as exc:
            raise NotFoundException(
                "Stored file bytes are unavailable in private storage.",
                code="STORAGE_OBJECT_NOT_FOUND",
            ) from exc

        is_xlsx = import_file.original_filename.lower().endswith(".xlsx") or (
            "spreadsheetml" in import_file.content_type.lower()
        )
        options = NormalizationOptions(
            date_format=date_format,
            decimal_format=decimal_format,
        )

        preview_limit = self.settings.MAX_PARSE_PREVIEW_ROWS
        normalized_rows = []
        with stream:
            if is_xlsx:
                row_iter = iter_xlsx_rows(
                    stream,
                    header_row_number=header_row_number,
                    worksheet_name=worksheet_name,
                    max_parse_rows=preview_limit,
                    max_columns=self.settings.MAX_PARSE_COLUMNS,
                )
            else:
                row_iter = iter_csv_rows(
                    stream,
                    header_row_number=header_row_number,
                    delimiter=delimiter,
                    max_parse_rows=preview_limit,
                    max_columns=self.settings.MAX_PARSE_COLUMNS,
                )

            bounded_iter = itertools.islice(row_iter, preview_limit)
            for nr in normalize_rows(
                document_type=document_type,
                field_mappings=field_mappings,
                rows=bounded_iter,
                options=options,
            ):
                normalized_rows.append(nr)

        response_rows: list[NormalizedRowPreviewResponse] = []
        normalized_count = 0
        failed_count = 0
        issue_total = 0

        for nr in normalized_rows:
            if nr.status == "normalized":
                normalized_count += 1
            else:
                failed_count += 1
            issue_total += len(nr.issues)

            response_rows.append(
                NormalizedRowPreviewResponse(
                    source_row_number=nr.source_row_number,
                    row_hash=nr.row_hash,
                    status=nr.status,
                    fields=[
                        NormalizedFieldPreviewResponse(
                            canonical_field=f.canonical_field,
                            source_column=f.source_column,
                            raw_value=f.raw_value,
                            normalized_value=f.json_value,
                            status=f.status,
                            error_code=f.error_code,
                            error_message=f.error_message,
                            applied_rule=f.applied_rule,
                        )
                        for f in nr.fields.values()
                    ],
                    unmapped_raw=nr.unmapped_raw,
                    issue_count=len(nr.issues),
                )
            )

        return NormalizedFilePreviewResponse(
            file_id=import_file.id,
            import_batch_id=import_file.import_batch_id,
            document_type=document_type,
            date_format=date_format,
            decimal_format=decimal_format,
            total_preview_rows=len(response_rows),
            normalized_row_count=normalized_count,
            failed_row_count=failed_count,
            field_issue_count=issue_total,
            mapped_fields=list(field_mappings.keys()),
            rows=response_rows,
        )
