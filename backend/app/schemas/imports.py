"""Pydantic v2 schemas for M03 WP-02 file upload and import batch management."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.financial_enums import FinancialDocumentType, ImportBatchStatus


class UploaderSummaryResponse(BaseModel):
    """Minimal uploader identity displayed in import history and details."""

    id: uuid.UUID
    username: str
    full_name: str


class DuplicateFileWarningResponse(BaseModel):
    """Non-blocking warning returned when a workspace already uploaded the same SHA-256."""

    is_duplicate: bool = True
    previous_import_file_id: uuid.UUID
    previous_import_batch_id: uuid.UUID
    previous_uploaded_at: datetime
    previous_filename: str
    message: str


class ImportFileResponse(BaseModel):
    """Uploaded file metadata (internal storage keys and paths are never exposed)."""

    id: uuid.UUID
    original_filename: str
    content_type: str
    file_size_bytes: int
    file_hash: str
    column_mapping_id: uuid.UUID | None = None
    duplicate_warning: DuplicateFileWarningResponse | None = None
    created_at: datetime


class ImportBatchSummaryResponse(BaseModel):
    """Summary item for paginated workspace import history."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    document_type: FinancialDocumentType
    status: ImportBatchStatus
    uploaded_by: UploaderSummaryResponse
    file_count: int
    primary_filename: str | None = None
    filenames: list[str]
    total_size_bytes: int
    total_rows: int
    valid_rows: int
    invalid_rows: int
    persisted_rows: int
    skipped_rows: int
    conflict_rows: int
    has_duplicate_files: bool
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_summary: str | None = None


class ImportBatchDetailResponse(ImportBatchSummaryResponse):
    """Detailed view of a single import batch and all its uploaded files."""

    correlation_id: str | None = None
    files: list[ImportFileResponse]


class ImportBatchUploadResponse(BaseModel):
    """Response returned after creating a new import batch from uploaded files."""

    batch: ImportBatchDetailResponse


class PaginatedImportBatchesResponse(BaseModel):
    """Paginated list of import batches scoped to the active workspace."""

    items: list[ImportBatchSummaryResponse]
    total: int
    limit: int
    offset: int
