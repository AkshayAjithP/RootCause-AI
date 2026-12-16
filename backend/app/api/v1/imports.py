"""Version 1 workspace-scoped file upload and import batch endpoints (/api/v1/imports)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceContext,
    get_workspace_context,
    require_workspace_roles,
)
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models.financial_enums import FinancialDocumentType, ImportBatchStatus
from app.models.membership import WorkspaceRole
from app.schemas.error import ErrorResponse
from app.schemas.imports import (
    ImportBatchDetailResponse,
    ImportBatchUploadResponse,
    PaginatedImportBatchesResponse,
)
from app.services.import_service import ImportService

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
