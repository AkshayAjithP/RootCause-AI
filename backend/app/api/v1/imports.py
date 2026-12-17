"""Version 1 workspace-scoped file upload and import batch endpoints (/api/v1/imports)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceContext,
    get_workspace_context,
    require_workspace_roles,
)
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models.financial_enums import (
    FinancialDocumentType,
    ImportBatchStatus,
    ImportRecordStatus,
    ValidationSeverity,
)
from app.models.membership import WorkspaceRole
from app.schemas.error import ErrorResponse
from app.schemas.imports import (
    ImportBatchDetailResponse,
    ImportBatchUploadResponse,
    PaginatedImportBatchesResponse,
)
from app.schemas.mappings import (
    FileParseRequest,
    MappingTemplateSummaryResponse,
    PaginatedMappingTemplatesResponse,
    ParsedFilePreviewResponse,
    SavedFileMappingResponse,
    SaveFileMappingRequest,
    UpdateMappingTemplateRequest,
)
from app.schemas.normalization import (
    NormalizedFilePreviewResponse,
    NormalizePreviewRequest,
)
from app.schemas.transactions import CommitBatchResponse
from app.schemas.validation import (
    PaginatedImportRecordsResponse,
    PaginatedValidationIssuesResponse,
    ValidateBatchRequest,
)
from app.services.import_service import ImportService
from app.services.mapping_service import MappingService
from app.services.normalization_service import NormalizationService
from app.services.transaction_commit_service import TransactionCommitService
from app.services.validation_service import ValidationService

router = APIRouter(prefix="/imports", tags=["Data Imports"])

IMPORT_ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Invalid upload or request parameters."},
    401: {"model": ErrorResponse, "description": "Authentication required."},
    403: {"model": ErrorResponse, "description": "Insufficient workspace permissions."},
    404: {"model": ErrorResponse, "description": "Import batch not found."},
    413: {"model": ErrorResponse, "description": "Upload file or batch exceeds size limit."},
}


def _correlation_id(request: Request) -> str | None:
    val = getattr(request.state, "correlation_id", None)
    return val if isinstance(val, str) else None


@router.post(
    "/batches",
    response_model=ImportBatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Upload financial CSV/Excel files into a new import batch",
)
async def create_import_batch(
    request: Request,
    document_type: FinancialDocumentType = Form(...),
    files: list[UploadFile] = File(...),
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> ImportBatchUploadResponse:
    """Create a workspace-scoped import batch from one or more CSV/XLSX files."""
    batch = await ImportService().create_batch_from_uploads(
        db,
        workspace_id=ctx.workspace.id,
        actor=ctx.user,
        document_type=document_type,
        uploads=files,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )
    return ImportBatchUploadResponse(batch=batch)


@router.get(
    "/batches",
    response_model=PaginatedImportBatchesResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="List import batches for the active workspace",
)
def list_import_batches(
    document_type: FinancialDocumentType | None = Query(default=None),
    batch_status: ImportBatchStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedImportBatchesResponse:
    """Return paginated import batch history for the active workspace."""
    return ImportService().list_batches(
        db,
        workspace_id=ctx.workspace.id,
        document_type=document_type,
        status=batch_status,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/batches/{batch_id}",
    response_model=ImportBatchDetailResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Get import batch details and uploaded files",
)
def get_import_batch_detail(
    batch_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> ImportBatchDetailResponse:
    """Return detailed metadata and file list for a workspace import batch."""
    return ImportService().get_batch_detail(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
    )


@router.post(
    "/batches/{batch_id}/validate",
    response_model=ImportBatchDetailResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Validate all mapped files in an import batch",
)
def validate_import_batch(
    request: Request,
    batch_id: uuid.UUID,
    payload: ValidateBatchRequest | None = None,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> ImportBatchDetailResponse:
    """Run synchronous chunked validation and persist ImportRecord/ValidationIssue rows."""
    opts = payload or ValidateBatchRequest()
    return ValidationService().validate_batch(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        actor=ctx.user,
        date_format=opts.date_format,
        decimal_format=opts.decimal_format,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


@router.get(
    "/batches/{batch_id}/records",
    response_model=PaginatedImportRecordsResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="List validated ImportRecord rows for a batch",
)
def list_import_batch_records(
    batch_id: uuid.UUID,
    record_status: ImportRecordStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedImportRecordsResponse:
    """List workspace-scoped ImportRecord rows and their validation issues."""
    return ValidationService().list_batch_records(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        status=record_status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/batches/{batch_id}/issues",
    response_model=PaginatedValidationIssuesResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="List ValidationIssue rows for a batch",
)
def list_import_batch_issues(
    batch_id: uuid.UUID,
    severity: ValidationSeverity | None = Query(default=None),
    issue_code: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedValidationIssuesResponse:
    """List workspace-scoped ValidationIssue entries for a batch."""
    return ValidationService().list_batch_issues(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        severity=severity,
        issue_code=issue_code,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/files/{file_id}/parse",
    response_model=ParsedFilePreviewResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Parse an uploaded file and return preview + deterministic mapping suggestions",
)
def parse_import_file(
    file_id: uuid.UUID,
    payload: FileParseRequest | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> ParsedFilePreviewResponse:
    """Parse stored CSV/XLSX bytes for preview, header selection, and mapping review."""
    opts = payload or FileParseRequest()
    return MappingService().parse_file_for_preview(
        db,
        workspace_id=ctx.workspace.id,
        file_id=file_id,
        worksheet_name=opts.worksheet_name,
        header_row_number=opts.header_row_number,
        delimiter=opts.delimiter,
    )


@router.post(
    "/files/{file_id}/normalize-preview",
    response_model=NormalizedFilePreviewResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Preview deterministic data normalization for a mapped import file",
)
def normalize_import_file_preview(
    file_id: uuid.UUID,
    payload: NormalizePreviewRequest | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> NormalizedFilePreviewResponse:
    """Run bounded in-memory normalization preview using the file's saved mapping."""
    opts = payload or NormalizePreviewRequest()
    return NormalizationService().normalize_file_preview(
        db,
        workspace_id=ctx.workspace.id,
        file_id=file_id,
        date_format=opts.date_format,
        decimal_format=opts.decimal_format,
    )


@router.put(
    "/files/{file_id}/mapping",
    response_model=SavedFileMappingResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Save column mapping for a file and optionally create a reusable template",
)
def save_import_file_mapping(
    request: Request,
    file_id: uuid.UUID,
    payload: SaveFileMappingRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> SavedFileMappingResponse:
    """Confirm and persist file-specific mapping or reusable workspace template."""
    return MappingService().save_file_mapping(
        db,
        workspace_id=ctx.workspace.id,
        file_id=file_id,
        actor=ctx.user,
        payload=payload,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


@router.get(
    "/mappings",
    response_model=PaginatedMappingTemplatesResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="List reusable mapping templates for the active workspace",
)
def list_mapping_templates(
    document_type: FinancialDocumentType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedMappingTemplatesResponse:
    """List workspace-scoped reusable column mapping templates."""
    return MappingService().list_templates(
        db,
        workspace_id=ctx.workspace.id,
        document_type=document_type,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/mappings/{mapping_id}",
    response_model=MappingTemplateSummaryResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Update a reusable mapping template",
)
def update_mapping_template(
    request: Request,
    mapping_id: uuid.UUID,
    payload: UpdateMappingTemplateRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> MappingTemplateSummaryResponse:
    """Update a workspace-scoped reusable column mapping template."""
    return MappingService().update_template(
        db,
        workspace_id=ctx.workspace.id,
        mapping_id=mapping_id,
        actor=ctx.user,
        payload=payload,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


@router.delete(
    "/mappings/{mapping_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Delete an unused reusable mapping template",
)
def delete_mapping_template(
    request: Request,
    mapping_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Delete an unreferenced reusable template in the active workspace."""
    MappingService().delete_template(
        db,
        workspace_id=ctx.workspace.id,
        mapping_id=mapping_id,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/batches/{batch_id}/commit",
    response_model=CommitBatchResponse,
    responses=IMPORT_ERROR_RESPONSES,
    summary="Commit eligible validated import records into financial documents",
)
def commit_import_batch(
    request: Request,
    batch_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> CommitBatchResponse:
    """Atomically commit validated import records into workspace financial documents."""
    res = TransactionCommitService().commit_batch(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )
    return CommitBatchResponse(
        batch_id=res.batch_id,
        status=res.status,
        total_rows=res.total_rows,
        persisted_rows=res.persisted_rows,
        skipped_rows=res.skipped_rows,
        conflict_rows=res.conflict_rows,
        invalid_rows=res.invalid_rows,
        documents_created=res.documents_created,
        lines_added=res.lines_added,
        change_sets_created=res.change_sets_created,
        vendor_cases_created=res.vendor_cases_created,
        group_errors=res.group_errors,
    )
