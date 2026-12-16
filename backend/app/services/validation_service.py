"""Streaming batch validation service persisting ImportRecord and ValidationIssue rows."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
)
from app.core.storage import FileStorageBackend, StorageError, get_file_storage
from app.models.financial_enums import (
    ImportBatchStatus,
    ImportRecordStatus,
    ValidationSeverity,
)
from app.models.imports import ColumnMapping, ImportFile, ImportRecord, ValidationIssue
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.import_repo import ImportRepository
from app.repositories.mapping_repo import MappingRepository
from app.repositories.validation_repo import ValidationRepository
from app.schemas.imports import ImportBatchDetailResponse
from app.schemas.validation import (
    ImportRecordResponse,
    PaginatedImportRecordsResponse,
    PaginatedValidationIssuesResponse,
    ValidationIssueResponse,
)
from app.services.import_service import ALLOWED_BATCH_TRANSITIONS, ImportService
from app.services.normalization.engine import normalize_rows
from app.services.normalization.models import (
    DecimalFormatHint,
    NormalizationOptions,
    NormalizedRowResult,
)
from app.services.parsers.canonical_fields import get_canonical_fields
from app.services.parsers.csv_parser import iter_csv_rows
from app.services.parsers.xlsx_parser import iter_xlsx_rows
from app.services.validation.duplicate_detector import WorkspaceDuplicateConflictDetector
from app.services.validation.models import ValidationIssueDraft
from app.services.validation.rules import (
    check_intra_batch_header_consistency,
    validate_normalized_row,
)

_VALIDATION_CHUNK_SIZE = 500


def _serialize_issue(issue: ValidationIssue) -> ValidationIssueResponse:
    return ValidationIssueResponse(
        id=issue.id,
        import_batch_id=issue.import_batch_id,
        import_record_id=issue.import_record_id,
        severity=issue.severity,
        issue_code=issue.issue_code,
        field_name=issue.field_name,
        message=issue.message,
        raw_value=issue.raw_value,
        created_at=issue.created_at,
    )


class ValidationService:
    """Orchestrates synchronous, bounded-chunk batch validation."""

    def __init__(
        self,
        *,
        import_repo: ImportRepository | None = None,
        mapping_repo: MappingRepository | None = None,
        validation_repo: ValidationRepository | None = None,
        audit_repo: AuditRepository | None = None,
        storage: FileStorageBackend | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.import_repo = import_repo or ImportRepository()
        self.mapping_repo = mapping_repo or MappingRepository()
        self.validation_repo = validation_repo or ValidationRepository()
        self.audit_repo = audit_repo or AuditRepository()
        self.settings = settings or get_settings()
        self._storage = storage

    def _get_storage(self) -> FileStorageBackend:
        return self._storage if self._storage is not None else get_file_storage(self.settings)

    def validate_batch(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        actor: User,
        date_format: str | None = None,
        decimal_format: DecimalFormatHint = "auto",
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> ImportBatchDetailResponse:
        batch = self.import_repo.get_batch_for_workspace(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        )
        if batch is None:
            raise NotFoundException(
                "Import batch not found.",
                code="IMPORT_BATCH_NOT_FOUND",
            )

        if ImportBatchStatus.VALIDATING not in ALLOWED_BATCH_TRANSITIONS[batch.status]:
            raise ConflictException(
                f"Import batch cannot be validated from status '{batch.status.value}'.",
                code="INVALID_BATCH_STATUS",
            )

        if self.validation_repo.has_persisted_records(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        ):
            raise ConflictException(
                "Cannot re-validate a batch that already has persisted records.",
                code="BATCH_ALREADY_PERSISTED",
            )

        ordered_files = sorted(batch.files, key=lambda f: (f.created_at, f.id))
        if not ordered_files:
            raise BadRequestException(
                "Import batch contains no files to validate.",
                code="NO_FILES_PROVIDED",
            )

        mappings_by_file: dict[uuid.UUID, ColumnMapping] = {}
        for f in ordered_files:
            if f.column_mapping_id is None:
                raise BadRequestException(
                    f"File '{f.original_filename}' must have a saved column mapping before validation.",
                    code="FILE_NOT_MAPPED",
                )
            mapping = self.mapping_repo.get_mapping_for_workspace(
                db,
                workspace_id=workspace_id,
                mapping_id=f.column_mapping_id,
            )
            if mapping is None:
                raise NotFoundException(
                    f"Column mapping for '{f.original_filename}' was not found.",
                    code="MAPPING_NOT_FOUND",
                )
            mappings_by_file[f.id] = mapping

        # Short Transaction 1: atomically claim batch -> VALIDATING before clearing prior unpersisted rows
        claimed = self.validation_repo.claim_batch_for_validation(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            started_at=datetime.now(UTC),
        )
        if not claimed:
            db.rollback()
            raise ConflictException(
                "Import batch is already validating or no longer eligible for validation.",
                code="INVALID_BATCH_STATUS",
            )

        self.validation_repo.clear_unpersisted_batch_validation(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        )
        db.commit()

        document_type = batch.document_type
        specs_by_name = {s.name: s for s in get_canonical_fields(document_type)}
        options = NormalizationOptions(
            date_format=date_format,
            decimal_format=decimal_format,
        )
        detector = WorkspaceDuplicateConflictDetector()
        seen_headers: dict[tuple[str, ...], dict[str, Any]] = {}
        storage = self._get_storage()

        totals = {
            "total": 0,
            "valid": 0,
            "invalid": 0,
            "skipped": 0,
            "conflict": 0,
        }

        try:
            for import_file in ordered_files:
                mapping = mappings_by_file[import_file.id]
                mapping_json = mapping.mapping_json or {}
                field_mappings: dict[str, str] = dict(mapping_json.get("field_mappings") or {})
                header_row_number = int(mapping_json.get("header_row_number") or 1)
                worksheet_name = mapping_json.get("worksheet_name")
                delimiter = mapping_json.get("delimiter")
                line_mapping_active = any(
                    specs_by_name[name].level == "line"
                    for name in field_mappings
                    if name in specs_by_name
                )

                try:
                    stream = storage.open_file(import_file.storage_key)
                except StorageError as exc:
                    raise NotFoundException(
                        f"Stored file bytes for '{import_file.original_filename}' are unavailable.",
                        code="STORAGE_OBJECT_NOT_FOUND",
                    ) from exc

                is_xlsx = import_file.original_filename.lower().endswith(".xlsx") or (
                    "spreadsheetml" in import_file.content_type.lower()
                )

                with stream:
                    if is_xlsx:
                        row_iter = iter_xlsx_rows(
                            stream,
                            header_row_number=header_row_number,
                            worksheet_name=worksheet_name,
                            max_parse_rows=self.settings.MAX_PARSE_ROWS,
                            max_columns=self.settings.MAX_PARSE_COLUMNS,
                        )
                    else:
                        row_iter = iter_csv_rows(
                            stream,
                            header_row_number=header_row_number,
                            delimiter=delimiter,
                            max_parse_rows=self.settings.MAX_PARSE_ROWS,
                            max_columns=self.settings.MAX_PARSE_COLUMNS,
                        )

                    chunk: list[NormalizedRowResult] = []
                    for norm_row in normalize_rows(
                        document_type=document_type,
                        field_mappings=field_mappings,
                        rows=row_iter,
                        options=options,
                    ):
                        chunk.append(norm_row)
                        if len(chunk) >= _VALIDATION_CHUNK_SIZE:
                            self._persist_chunk(
                                db,
                                workspace_id=workspace_id,
                                batch_id=batch_id,
                                import_file=import_file,
                                document_type=document_type,
                                line_mapping_active=line_mapping_active,
                                chunk=chunk,
                                detector=detector,
                                seen_headers=seen_headers,
                                totals=totals,
                            )
                            chunk.clear()

                    if chunk:
                        self._persist_chunk(
                            db,
                            workspace_id=workspace_id,
                            batch_id=batch_id,
                            import_file=import_file,
                            document_type=document_type,
                            line_mapping_active=line_mapping_active,
                            chunk=chunk,
                            detector=detector,
                            seen_headers=seen_headers,
                            totals=totals,
                        )
                        chunk.clear()

            # Finalization transaction -> VALIDATED
            batch_obj = self.import_repo.get_batch_for_workspace(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
            )
            assert batch_obj is not None
            batch_obj.total_rows = totals["total"]
            batch_obj.valid_rows = totals["valid"]
            batch_obj.invalid_rows = totals["invalid"]
            batch_obj.skipped_rows = totals["skipped"]
            batch_obj.conflict_rows = totals["conflict"]
            batch_obj.status = ImportBatchStatus.VALIDATED
            batch_obj.completed_at = datetime.now(UTC)

            self.audit_repo.record_event(
                db,
                event_type="import.batch_validated",
                actor_user_id=actor.id,
                workspace_id=workspace_id,
                target_type="import_batch",
                target_id=str(batch_id),
                metadata_json=totals,
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            failed_batch = self.import_repo.get_batch_for_workspace(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
            )
            if failed_batch is not None:
                failed_batch.status = ImportBatchStatus.FAILED
                failed_batch.error_summary = str(exc)[:500]
                failed_batch.completed_at = datetime.now(UTC)
                self.audit_repo.record_event(
                    db,
                    event_type="import.batch_validation_failed",
                    actor_user_id=actor.id,
                    workspace_id=workspace_id,
                    target_type="import_batch",
                    target_id=str(batch_id),
                    metadata_json={"error": str(exc)[:200]},
                    correlation_id=correlation_id,
                    ip_address=ip_address,
                )
                db.commit()
            raise

        return ImportService().get_batch_detail(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        )

    def _persist_chunk(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        import_file: ImportFile,
        document_type: Any,
        line_mapping_active: bool,
        chunk: list[NormalizedRowResult],
        detector: WorkspaceDuplicateConflictDetector,
        seen_headers: dict[tuple[str, ...], dict[str, Any]],
        totals: dict[str, int],
    ) -> None:
        dup_outcomes = detector.check_chunk(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            rows=[(r.row_hash, r.normalized_payload) for r in chunk],
        )

        for norm_row, dup_outcome in zip(chunk, dup_outcomes, strict=True):
            issues: list[ValidationIssueDraft] = validate_normalized_row(
                document_type=document_type,
                normalized_row=norm_row,
                line_mapping_active=line_mapping_active,
            )
            header_issue = check_intra_batch_header_consistency(
                document_type=document_type,
                normalized_payload=norm_row.normalized_payload,
                seen_headers=seen_headers,
            )
            if header_issue is not None:
                issues.append(header_issue)

            if dup_outcome.issue is not None:
                issues.append(dup_outcome.issue)

            has_error = any(i.severity == ValidationSeverity.ERROR for i in issues)
            if has_error:
                record_status = ImportRecordStatus.INVALID
                totals["invalid"] += 1
            elif dup_outcome.override_status == ImportRecordStatus.DUPLICATE_SKIPPED:
                record_status = ImportRecordStatus.DUPLICATE_SKIPPED
                totals["skipped"] += 1
            elif dup_outcome.override_status == ImportRecordStatus.CONFLICT_PENDING:
                record_status = ImportRecordStatus.CONFLICT_PENDING
                totals["conflict"] += 1
            else:
                record_status = ImportRecordStatus.VALID
                totals["valid"] += 1

            totals["total"] += 1

            rec_id = uuid.uuid4()
            rec = ImportRecord(
                id=rec_id,
                workspace_id=workspace_id,
                import_batch_id=batch_id,
                import_file_id=import_file.id,
                row_number=norm_row.source_row_number,
                row_hash=norm_row.row_hash,
                raw_payload=norm_row.raw_payload,
                normalized_payload=norm_row.normalized_payload,
                status=record_status,
                conflict_reason=dup_outcome.conflict_reason,
            )
            db.add(rec)

            for draft in issues:
                db.add(
                    ValidationIssue(
                        workspace_id=workspace_id,
                        import_batch_id=batch_id,
                        import_record_id=rec_id,
                        severity=draft.severity,
                        issue_code=draft.issue_code,
                        field_name=draft.field_name,
                        message=draft.message,
                        raw_value=draft.raw_value[:500] if draft.raw_value else None,
                    )
                )

        db.commit()

    def list_batch_records(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        status: ImportRecordStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedImportRecordsResponse:
        batch = self.import_repo.get_batch_for_workspace(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        )
        if batch is None:
            raise NotFoundException("Import batch not found.", code="IMPORT_BATCH_NOT_FOUND")

        records, total = self.validation_repo.list_records_paginated(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            status=status,
            limit=limit,
            offset=offset,
        )
        items = [
            ImportRecordResponse(
                id=rec.id,
                import_batch_id=rec.import_batch_id,
                import_file_id=rec.import_file_id,
                row_number=rec.row_number,
                row_hash=rec.row_hash,
                status=rec.status,
                conflict_reason=rec.conflict_reason,
                raw_payload=rec.raw_payload,
                normalized_payload=rec.normalized_payload,
                validation_issues=[_serialize_issue(i) for i in rec.validation_issues],
                created_at=rec.created_at,
            )
            for rec in records
        ]
        return PaginatedImportRecordsResponse(items=items, total=total, limit=limit, offset=offset)

    def list_batch_issues(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        severity: ValidationSeverity | None = None,
        issue_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedValidationIssuesResponse:
        batch = self.import_repo.get_batch_for_workspace(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
        )
        if batch is None:
            raise NotFoundException("Import batch not found.", code="IMPORT_BATCH_NOT_FOUND")

        issues, total = self.validation_repo.list_issues_paginated(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            severity=severity,
            issue_code=issue_code,
            limit=limit,
            offset=offset,
        )
        return PaginatedValidationIssuesResponse(
            items=[_serialize_issue(i) for i in issues],
            total=total,
            limit=limit,
            offset=offset,
        )
