"""Version 1 workspace-scoped transaction, resolution, and linking endpoints (/api/v1/transactions)."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceContext,
    get_workspace_context,
    require_workspace_roles,
)
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models.financial_enums import (
    ChangeSetStatus,
    DocumentLinkStatus,
    DocumentLinkType,
    FinancialDocumentType,
    VendorResolutionStatus,
)
from app.models.membership import WorkspaceRole
from app.schemas.error import ErrorResponse
from app.schemas.transactions import (
    CreateVendorAliasRequest,
    DocumentChangeSetDetailResponse,
    DocumentChangeSetSummaryResponse,
    DocumentLinkStateResponse,
    ManualLinkRequest,
    ManualUnlinkRequest,
    PaginatedDocumentChangeSetsResponse,
    PaginatedLinkHistoryResponse,
    PaginatedLinkStatesResponse,
    PaginatedTransactionsResponse,
    PaginatedVendorResolutionCasesResponse,
    PaginatedVendorsResponse,
    ResolveChangeSetRequest,
    ResolveVendorCaseRequest,
    TransactionDetailResponse,
    VendorAliasResponse,
    VendorDetailResponse,
    VendorResolutionCaseDetailResponse,
    VendorResolutionCaseSummaryResponse,
)
from app.services.document_linking_service import DocumentLinkingService
from app.services.resolution_service import ResolutionService
from app.services.transaction_query_service import (
    TransactionQueryService,
    _serialize_link_state,
)

router = APIRouter(prefix="/transactions", tags=["Transactions"])

TX_ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Invalid request or business rule violation."},
    401: {"model": ErrorResponse, "description": "Authentication required."},
    403: {"model": ErrorResponse, "description": "Insufficient workspace permissions."},
    404: {"model": ErrorResponse, "description": "Resource not found in workspace."},
    409: {"model": ErrorResponse, "description": "Conflicting or stale resource state."},
}


def _correlation_id(request: Request) -> str | None:
    val = getattr(request.state, "correlation_id", None)
    return val if isinstance(val, str) else None


@router.get(
    "",
    response_model=PaginatedTransactionsResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List workspace financial transactions",
)
def list_transactions(
    document_type: FinancialDocumentType | None = Query(default=None),
    vendor_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    doc_status: str | None = Query(default=None, alias="status", max_length=64),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedTransactionsResponse:
    """List workspace-scoped financial documents with filtering and pagination."""
    return TransactionQueryService().list_transactions(
        db,
        workspace_id=ctx.workspace.id,
        document_type=document_type,
        vendor_id=vendor_id,
        search=search,
        status=doc_status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


# ------------------------------------------------------------------
# Relationship States, History & Manual Linking
# ------------------------------------------------------------------


@router.get(
    "/links/states",
    response_model=PaginatedLinkStatesResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List document link states for review",
)
def list_link_states(
    link_status: DocumentLinkStatus | None = Query(default=None, alias="status"),
    link_type: DocumentLinkType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedLinkStatesResponse:
    """List workspace document relationship states (e.g., unmatched, ambiguous)."""
    return TransactionQueryService().list_link_states(
        db,
        workspace_id=ctx.workspace.id,
        status=link_status,
        link_type=link_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/links/history",
    response_model=PaginatedLinkHistoryResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List append-only document link audit history",
)
def list_link_history(
    link_type: DocumentLinkType | None = Query(default=None),
    source_document_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedLinkHistoryResponse:
    """List append-only relationship matching and manual resolution history."""
    return TransactionQueryService().list_link_history(
        db,
        workspace_id=ctx.workspace.id,
        link_type=link_type,
        source_document_id=source_document_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/links/manual",
    response_model=DocumentLinkStateResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Manually link two workspace financial documents",
)
def manual_link_documents(
    request: Request,
    payload: ManualLinkRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> DocumentLinkStateResponse:
    """Manually establish a workspace-scoped document relationship."""
    state = DocumentLinkingService().manual_link(
        db,
        workspace_id=ctx.workspace.id,
        link_type=payload.link_type,
        source_document_id=payload.source_document_id,
        target_document_id=payload.target_document_id,
        reason=payload.reason,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )
    return _serialize_link_state(state)


@router.post(
    "/links/unlink",
    response_model=DocumentLinkStateResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Manually unlink a workspace financial document relationship",
)
def manual_unlink_documents(
    request: Request,
    payload: ManualUnlinkRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> DocumentLinkStateResponse:
    """Manually unlink an existing relationship while preserving audit history."""
    state = DocumentLinkingService().manual_unlink(
        db,
        workspace_id=ctx.workspace.id,
        link_type=payload.link_type,
        source_document_id=payload.source_document_id,
        target_document_id=payload.target_document_id,
        reason=payload.reason,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )
    return _serialize_link_state(state)


# ------------------------------------------------------------------
# Document Change Sets
# ------------------------------------------------------------------


@router.get(
    "/change-sets",
    response_model=PaginatedDocumentChangeSetsResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List document-level change sets",
)
def list_change_sets(
    batch_id: uuid.UUID | None = Query(default=None),
    cs_status: ChangeSetStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedDocumentChangeSetsResponse:
    """List workspace document change sets."""
    return ResolutionService().list_change_sets(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        status=cs_status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/change-sets/{change_set_id}",
    response_model=DocumentChangeSetDetailResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Get document change-set snapshots, diff, and contributing records",
)
def get_change_set_detail(
    change_set_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentChangeSetDetailResponse:
    """Retrieve original/proposed snapshots and contributing records for a change set."""
    return ResolutionService().get_change_set_detail(
        db,
        workspace_id=ctx.workspace.id,
        change_set_id=change_set_id,
    )


@router.post(
    "/change-sets/{change_set_id}/resolve",
    response_model=DocumentChangeSetSummaryResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Accept or reject a pending document change set",
)
def resolve_change_set(
    request: Request,
    change_set_id: uuid.UUID,
    payload: ResolveChangeSetRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> DocumentChangeSetSummaryResponse:
    """Atomically accept or reject a pending document change set."""
    return ResolutionService().resolve_change_set(
        db,
        workspace_id=ctx.workspace.id,
        change_set_id=change_set_id,
        req=payload,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


# ------------------------------------------------------------------
# Vendor Resolution Cases & Workspace Vendors
# ------------------------------------------------------------------


@router.get(
    "/vendor-resolutions",
    response_model=PaginatedVendorResolutionCasesResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List ambiguous vendor resolution cases",
)
def list_vendor_resolutions(
    batch_id: uuid.UUID | None = Query(default=None),
    case_status: VendorResolutionStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedVendorResolutionCasesResponse:
    """List workspace vendor resolution cases."""
    return ResolutionService().list_vendor_cases(
        db,
        workspace_id=ctx.workspace.id,
        batch_id=batch_id,
        status=case_status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/vendor-resolutions/{case_id}",
    response_model=VendorResolutionCaseDetailResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Get vendor resolution case details and held records",
)
def get_vendor_resolution_detail(
    case_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> VendorResolutionCaseDetailResponse:
    """Retrieve candidate vendors and held import records for a resolution case."""
    return ResolutionService().get_vendor_case_detail(
        db,
        workspace_id=ctx.workspace.id,
        case_id=case_id,
    )


@router.post(
    "/vendor-resolutions/{case_id}/resolve",
    response_model=VendorResolutionCaseSummaryResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Resolve or reject an ambiguous vendor resolution case",
)
def resolve_vendor_case(
    request: Request,
    case_id: uuid.UUID,
    payload: ResolveVendorCaseRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> VendorResolutionCaseSummaryResponse:
    """Resolve an ambiguous vendor case (select existing, create new, or reject)."""
    return ResolutionService().resolve_vendor_case(
        db,
        workspace_id=ctx.workspace.id,
        case_id=case_id,
        req=payload,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


@router.get(
    "/vendors",
    response_model=PaginatedVendorsResponse,
    responses=TX_ERROR_RESPONSES,
    summary="List workspace vendors",
)
def list_vendors(
    search: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> PaginatedVendorsResponse:
    """List workspace-scoped canonical vendors."""
    return TransactionQueryService().list_vendors(
        db,
        workspace_id=ctx.workspace.id,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/vendors/{vendor_id}",
    response_model=VendorDetailResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Get workspace vendor detail and aliases",
)
def get_vendor_detail(
    vendor_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> VendorDetailResponse:
    """Retrieve a workspace vendor and its confirmed aliases."""
    return TransactionQueryService().get_vendor_detail(
        db,
        workspace_id=ctx.workspace.id,
        vendor_id=vendor_id,
    )


@router.post(
    "/vendors/{vendor_id}/aliases",
    response_model=VendorAliasResponse,
    status_code=status.HTTP_201_CREATED,
    responses=TX_ERROR_RESPONSES,
    summary="Create a confirmed vendor alias",
)
def create_vendor_alias(
    request: Request,
    vendor_id: uuid.UUID,
    payload: CreateVendorAliasRequest,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN, WorkspaceRole.ANALYST)
    ),
    db: Session = Depends(get_db),
) -> VendorAliasResponse:
    """Register a confirmed alias for an existing workspace vendor."""
    return TransactionQueryService().create_vendor_alias(
        db,
        workspace_id=ctx.workspace.id,
        vendor_id=vendor_id,
        alias_name=payload.alias_name,
        actor=ctx.user,
        correlation_id=_correlation_id(request),
        ip_address=get_client_ip(request),
    )


# ------------------------------------------------------------------
# Transaction Detail (declared after static sub-paths)
# ------------------------------------------------------------------


@router.get(
    "/{document_type}/{document_id}",
    response_model=TransactionDetailResponse,
    responses=TX_ERROR_RESPONSES,
    summary="Get full financial transaction detail",
)
def get_transaction_detail(
    document_type: FinancialDocumentType,
    document_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> TransactionDetailResponse:
    """Retrieve header, lines, link states/history, revisions, and import provenance."""
    return TransactionQueryService().get_transaction_detail(
        db,
        workspace_id=ctx.workspace.id,
        document_type=document_type,
        document_id=document_id,
    )
