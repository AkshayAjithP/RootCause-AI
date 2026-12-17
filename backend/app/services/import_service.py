"""Service layer for file upload, private storage persistence, and import history."""

from __future__ import annotations

import logging
import uuid

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.storage import FileStorageBackend, StorageError, get_file_storage
from app.models.financial_enums import FinancialDocumentType, ImportBatchStatus
from app.models.imports import ImportBatch, ImportFile
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.import_repo import ImportRepository
from app.schemas.imports import (
    DuplicateFileWarningResponse,
    ImportBatchDetailResponse,
    ImportBatchSummaryResponse,
    ImportFileResponse,
    PaginatedImportBatchesResponse,
    UploaderSummaryResponse,
)
from app.services.file_validation import ValidatedUploadFile, read_and_validate_upload

logger = logging.getLogger("app.imports")

ALLOWED_BATCH_TRANSITIONS: dict[ImportBatchStatus, frozenset[ImportBatchStatus]] = {
    ImportBatchStatus.PENDING: frozenset(
        {ImportBatchStatus.VALIDATING, ImportBatchStatus.FAILED}
    ),
    ImportBatchStatus.VALIDATING: frozenset(
        {ImportBatchStatus.VALIDATED, ImportBatchStatus.FAILED}
    ),
    ImportBatchStatus.VALIDATED: frozenset(
        {
            ImportBatchStatus.VALIDATING,
            ImportBatchStatus.IMPORTING,
            ImportBatchStatus.FAILED,
        }
    ),
    ImportBatchStatus.IMPORTING: frozenset(
        {
            ImportBatchStatus.COMPLETED,
            ImportBatchStatus.COMPLETED_WITH_ERRORS,
            ImportBatchStatus.FAILED,
        }
    ),
    ImportBatchStatus.COMPLETED: frozenset(),
    ImportBatchStatus.COMPLETED_WITH_ERRORS: frozenset(),
    ImportBatchStatus.FAILED: frozenset(
        {
            ImportBatchStatus.VALIDATING,
            ImportBatchStatus.IMPORTING,
        }
    ),
}

_DUPLICATE_WARNING_MESSAGE = (
    "A file with identical SHA-256 content was previously uploaded in this workspace. "
    "Duplicate file upload is allowed; row-level deduplication will run during import processing."
)


def _build_storage_key(
    *,
    workspace_id: uuid.UUID,
    batch_id: uuid.UUID,
    file_id: uuid.UUID,
    extension: str,
) -> str:
    return f"workspaces/{workspace_id}/imports/{batch_id}/{file_id}.{extension}"


def _build_duplicate_warning(prior: ImportFile) -> DuplicateFileWarningResponse:
    return DuplicateFileWarningResponse(
        is_duplicate=True,
        previous_import_file_id=prior.id,
        previous_import_batch_id=prior.import_batch_id,
        previous_uploaded_at=prior.created_at,
        previous_filename=prior.original_filename,
        message=_DUPLICATE_WARNING_MESSAGE,
    )


def _uploader_summary(user: User) -> UploaderSummaryResponse:
    return UploaderSummaryResponse(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
    )


class ImportService:
    """Orchestrates workspace-scoped file uploads and import batch queries."""

    def __init__(
        self,
        *,
        import_repo: ImportRepository | None = None,
        audit_repo: AuditRepository | None = None,
        storage: FileStorageBackend | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.import_repo = import_repo or ImportRepository()
        self.audit_repo = audit_repo or AuditRepository()
        self.settings = settings or get_settings()
        self._storage = storage

    def _get_storage(self) -> FileStorageBackend:
        return self._storage if self._storage is not None else get_file_storage(self.settings)

    async def create_batch_from_uploads(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        actor: User,
        document_type: FinancialDocumentType,
        uploads: list[UploadFile],
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> ImportBatchDetailResponse:
        if not uploads:
            raise BadRequestException(
                "At least one file must be uploaded.",
                code="NO_FILES_PROVIDED",
            )
        if len(uploads) > self.settings.MAX_UPLOAD_FILES_PER_BATCH:
            raise BadRequestException(
                f"A maximum of {self.settings.MAX_UPLOAD_FILES_PER_BATCH} files can be uploaded per batch.",
                code="TOO_MANY_FILES",
            )

        storage = self._get_storage()
        validated_files: list[ValidatedUploadFile] = []
        remaining_budget = self.settings.MAX_UPLOAD_BATCH_SIZE_BYTES
        written_keys: list[str] = []

        try:
            for upload in uploads:
                validated = await read_and_validate_upload(
                    upload,
                    max_file_size=self.settings.MAX_UPLOAD_FILE_SIZE_BYTES,
                    remaining_batch_budget=remaining_budget,
                )
                validated_files.append(validated)
                remaining_budget -= validated.file_size_bytes

            hashes = {vf.file_hash for vf in validated_files}
            prior_by_hash = self.import_repo.find_latest_files_by_hashes(
                db,
                workspace_id=workspace_id,
                file_hashes=hashes,
            )

            batch_id = uuid.uuid4()
            file_entries: list[tuple[uuid.UUID, ValidatedUploadFile, str, ImportFile | None]] = []
            for vf in validated_files:
                file_id = uuid.uuid4()
                key = _build_storage_key(
                    workspace_id=workspace_id,
                    batch_id=batch_id,
                    file_id=file_id,
                    extension=vf.extension,
                )
                storage.put_file(
                    key,
                    vf.stream,
                    content_type=vf.canonical_content_type,
                    expected_size=vf.file_size_bytes,
                )
                written_keys.append(key)
                file_entries.append((file_id, vf, key, prior_by_hash.get(vf.file_hash)))

            try:
                batch = self.import_repo.create_batch(
                    db,
                    batch_id=batch_id,
                    workspace_id=workspace_id,
                    uploaded_by_user_id=actor.id,
                    document_type=document_type,
                    correlation_id=correlation_id,
                )
                created_files: list[tuple[ImportFile, ImportFile | None]] = []
                for file_id, vf, key, prior in file_entries:
                    created_file = self.import_repo.create_file(
                        db,
                        file_id=file_id,
                        workspace_id=workspace_id,
                        import_batch_id=batch_id,
                        original_filename=vf.original_filename,
                        content_type=vf.canonical_content_type,
                        file_size_bytes=vf.file_size_bytes,
                        file_hash=vf.file_hash,
                        storage_provider=storage.provider,
                        storage_key=key,
                    )
                    created_files.append((created_file, prior))

                self.audit_repo.record_event(
                    db,
                    event_type="import.batch_created",
                    actor_user_id=actor.id,
                    workspace_id=workspace_id,
                    target_type="import_batch",
                    target_id=str(batch_id),
                    metadata_json={
                        "document_type": document_type.value,
                        "file_count": len(created_files),
                        "total_size_bytes": sum(f.file_size_bytes for f, _ in created_files),
                        "duplicate_file_count": sum(1 for _, p in created_files if p is not None),
                    },
                    correlation_id=correlation_id,
                    ip_address=ip_address,
                )
                db.commit()
                db.refresh(batch)
                for created_file, _ in created_files:
                    db.refresh(created_file)
            except Exception:
                db.rollback()
                self._cleanup_storage_keys(storage, written_keys, correlation_id=correlation_id)
                raise

            return self._serialize_batch_detail(
                batch=batch,
                uploader=actor,
                files_with_warnings=created_files,
            )
        except StorageError:
            self._cleanup_storage_keys(storage, written_keys, correlation_id=correlation_id)
            raise
        except Exception:
            if written_keys:
                self._cleanup_storage_keys(storage, written_keys, correlation_id=correlation_id)
            raise
        finally:
            for vf in validated_files:
                vf.close()

    def _cleanup_storage_keys(
        self,
        storage: FileStorageBackend,
        keys: list[str],
        *,
        correlation_id: str | None,
    ) -> None:
        for key in list(keys):
            try:
                storage.delete_file(key)
            except Exception:
                logger.warning(
                    "Failed to clean up orphaned upload object (correlation_id=%s)",
                    correlation_id,
                    exc_info=True,
                )
        keys.clear()

    def list_batches(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType | None = None,
        status: ImportBatchStatus | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedImportBatchesResponse:
        batches, total = self.import_repo.list_batches_paginated(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            status=status,
            search=search,
            limit=limit,
            offset=offset,
        )
        duplicate_batch_ids = self.import_repo.get_duplicate_batch_ids(
            db,
            workspace_id=workspace_id,
            batches=batches,
        )
        items = [
            self._serialize_batch_summary(
                batch=batch,
                has_duplicate_files=batch.id in duplicate_batch_ids,
            )
            for batch in batches
        ]
        return PaginatedImportBatchesResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_batch_detail(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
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

        ordered_files = sorted(batch.files, key=lambda f: (f.created_at, f.id))
        files_with_warnings: list[tuple[ImportFile, ImportFile | None]] = []
        for f in ordered_files:
            prior = self.import_repo.find_prior_file_for_hash(
                db,
                workspace_id=workspace_id,
                file_hash=f.file_hash,
                before_created_at=f.created_at,
                exclude_file_id=f.id,
            )
            files_with_warnings.append((f, prior))

        return self._serialize_batch_detail(
            batch=batch,
            uploader=batch.uploaded_by_user,
            files_with_warnings=files_with_warnings,
        )

    def _serialize_batch_summary(
        self,
        *,
        batch: ImportBatch,
        has_duplicate_files: bool,
    ) -> ImportBatchSummaryResponse:
        ordered_files = sorted(batch.files, key=lambda f: (f.created_at, f.id))
        filenames = [f.original_filename for f in ordered_files]
        return ImportBatchSummaryResponse(
            id=batch.id,
            workspace_id=batch.workspace_id,
            document_type=batch.document_type,
            status=batch.status,
            uploaded_by=_uploader_summary(batch.uploaded_by_user),
            file_count=len(ordered_files),
            primary_filename=filenames[0] if filenames else None,
            filenames=filenames,
            total_size_bytes=sum(f.file_size_bytes for f in ordered_files),
            total_rows=batch.total_rows,
            valid_rows=batch.valid_rows,
            invalid_rows=batch.invalid_rows,
            persisted_rows=batch.persisted_rows,
            skipped_rows=batch.skipped_rows,
            conflict_rows=batch.conflict_rows,
            has_duplicate_files=has_duplicate_files,
            created_at=batch.created_at,
            started_at=batch.started_at,
            completed_at=batch.completed_at,
            error_summary=batch.error_summary,
        )

    def _serialize_batch_detail(
        self,
        *,
        batch: ImportBatch,
        uploader: User,
        files_with_warnings: list[tuple[ImportFile, ImportFile | None]],
    ) -> ImportBatchDetailResponse:
        file_responses = [
            ImportFileResponse(
                id=f.id,
                original_filename=f.original_filename,
                content_type=f.content_type,
                file_size_bytes=f.file_size_bytes,
                file_hash=f.file_hash,
                column_mapping_id=f.column_mapping_id,
                duplicate_warning=_build_duplicate_warning(prior) if prior is not None else None,
                created_at=f.created_at,
            )
            for f, prior in files_with_warnings
        ]
        filenames = [f.original_filename for f, _ in files_with_warnings]
        return ImportBatchDetailResponse(
            id=batch.id,
            workspace_id=batch.workspace_id,
            document_type=batch.document_type,
            status=batch.status,
            uploaded_by=_uploader_summary(uploader),
            file_count=len(file_responses),
            primary_filename=filenames[0] if filenames else None,
            filenames=filenames,
            total_size_bytes=sum(f.file_size_bytes for f, _ in files_with_warnings),
            total_rows=batch.total_rows,
            valid_rows=batch.valid_rows,
            invalid_rows=batch.invalid_rows,
            persisted_rows=batch.persisted_rows,
            skipped_rows=batch.skipped_rows,
            conflict_rows=batch.conflict_rows,
            has_duplicate_files=any(prior is not None for _, prior in files_with_warnings),
            created_at=batch.created_at,
            started_at=batch.started_at,
            completed_at=batch.completed_at,
            error_summary=batch.error_summary,
            correlation_id=batch.correlation_id,
            files=file_responses,
        )
