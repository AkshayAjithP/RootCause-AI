"""Version 1 workspace, membership, and invitation endpoints (/api/v1/workspaces)."""

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthenticatedPrincipal,
    WorkspaceContext,
    get_current_active_user,
    get_email_sender,
    get_workspace_context,
    require_workspace_roles,
)
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models.invitation import WorkspaceInvitation
from app.models.membership import WorkspaceRole
from app.schemas.admin import AdminAuditLogResponse, PaginatedAuditLogsResponse
from app.schemas.auth import MessageResponse
from app.schemas.error import ErrorResponse
from app.schemas.workspace import (
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationStatus,
    MembershipRoleUpdateRequest,
    WorkspaceDetailResponse,
    WorkspaceInvitationResponse,
    WorkspaceMemberResponse,
    WorkspaceMembershipSummaryResponse,
    WorkspaceUpdateRequest,
)
from app.services.email_service import EmailSender
from app.services.invitation_service import InvitationService
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])

WORKSPACE_ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Invalid request or workspace mismatch."},
    401: {"model": ErrorResponse, "description": "Authentication required."},
    403: {"model": ErrorResponse, "description": "Insufficient permissions."},
    404: {"model": ErrorResponse, "description": "Resource not found."},
    409: {"model": ErrorResponse, "description": "Resource conflict."},
}


def _correlation_id(request: Request) -> str | None:
    val = getattr(request.state, "correlation_id", None)
    return val if isinstance(val, str) else None


def _compute_invitation_status(inv: WorkspaceInvitation) -> InvitationStatus:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.revoked_at is not None:
        return "revoked"
    expires_at = (
        inv.expires_at.replace(tzinfo=timezone.utc)
        if inv.expires_at.tzinfo is None
        else inv.expires_at
    )
    if expires_at <= datetime.now(timezone.utc):
        return "expired"
    return "pending"


def _to_invitation_response(inv: WorkspaceInvitation) -> WorkspaceInvitationResponse:
    return WorkspaceInvitationResponse(
        id=inv.id,
        workspace_id=inv.workspace_id,
        invited_email=inv.invited_email,
        role=inv.role,
        status=_compute_invitation_status(inv),
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        created_at=inv.created_at,
    )


@router.get(
    "",
    response_model=list[WorkspaceMembershipSummaryResponse],
    summary="List active workspaces for the authenticated user",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def list_my_workspaces(
    principal: AuthenticatedPrincipal = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[WorkspaceMembershipSummaryResponse]:
    rows = WorkspaceService().list_user_workspaces(db, principal.user.id)
    return [
        WorkspaceMembershipSummaryResponse(
            workspace_id=ws.id,
            name=ws.name,
            slug=ws.slug,
            is_active=ws.is_active,
            role=membership.role,
            created_at=ws.created_at,
        )
        for ws, membership in rows
    ]


@router.post(
    "/invitations/accept",
    response_model=WorkspaceMembershipSummaryResponse,
    summary="Accept a workspace invitation using the secret token",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def accept_invitation(
    payload: InvitationAcceptRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> WorkspaceMembershipSummaryResponse:
    workspace, membership = InvitationService().accept_invitation(
        db,
        raw_token=payload.token,
        current_user=principal.user,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return WorkspaceMembershipSummaryResponse(
        workspace_id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        is_active=workspace.is_active,
        role=membership.role,
        created_at=workspace.created_at,
    )


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceDetailResponse,
    summary="Get workspace details",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def get_workspace_details(
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> WorkspaceDetailResponse:
    ws = ctx.workspace
    return WorkspaceDetailResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        is_active=ws.is_active,
        role=ctx.membership.role,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceDetailResponse,
    summary="Update workspace name (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def update_workspace(
    payload: WorkspaceUpdateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> WorkspaceDetailResponse:
    ws = WorkspaceService().update_workspace_name(
        db,
        workspace=ctx.workspace,
        actor_user_id=ctx.user.id,
        name=payload.name,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return WorkspaceDetailResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        is_active=ws.is_active,
        role=ctx.membership.role,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.get(
    "/{workspace_id}/members",
    response_model=list[WorkspaceMemberResponse],
    summary="List active workspace members",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def list_workspace_members(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[WorkspaceMemberResponse]:
    rows = WorkspaceService().list_members(db, ctx.workspace.id)
    return [
        WorkspaceMemberResponse(
            id=membership.id,
            user_id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=membership.role,
            is_active=membership.is_active,
            created_at=membership.created_at,
        )
        for membership, user in rows
    ]


@router.patch(
    "/{workspace_id}/members/{member_id}",
    response_model=WorkspaceMemberResponse,
    summary="Update a member's workspace role (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def update_member_role(
    member_id: uuid.UUID,
    payload: MembershipRoleUpdateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> WorkspaceMemberResponse:
    membership, user = WorkspaceService().update_member_role(
        db,
        workspace_id=ctx.workspace.id,
        member_id=member_id,
        new_role=payload.role,
        actor_user_id=ctx.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return WorkspaceMemberResponse(
        id=membership.id,
        user_id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        is_active=membership.is_active,
        created_at=membership.created_at,
    )


@router.delete(
    "/{workspace_id}/members/{member_id}",
    response_model=MessageResponse,
    summary="Remove a member from the workspace (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def remove_workspace_member(
    member_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> MessageResponse:
    WorkspaceService().remove_member(
        db,
        workspace_id=ctx.workspace.id,
        member_id=member_id,
        actor_user_id=ctx.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return MessageResponse(message="Workspace member removed successfully.")


@router.get(
    "/{workspace_id}/invitations",
    response_model=list[WorkspaceInvitationResponse],
    summary="List workspace invitations (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def list_workspace_invitations(
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> list[WorkspaceInvitationResponse]:
    invitations = InvitationService().list_invitations(db, ctx.workspace.id)
    return [_to_invitation_response(inv) for inv in invitations]


@router.post(
    "/{workspace_id}/invitations",
    response_model=WorkspaceInvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a workspace invitation (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def create_workspace_invitation(
    payload: InvitationCreateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> WorkspaceInvitationResponse:
    invitation = InvitationService(email_sender=email_sender).create_invitation(
        db,
        workspace=ctx.workspace,
        invited_email=payload.email,
        role=payload.role,
        actor_user_id=ctx.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return _to_invitation_response(invitation)


@router.post(
    "/{workspace_id}/invitations/{invitation_id}/resend",
    response_model=WorkspaceInvitationResponse,
    summary="Resend a pending or expired invitation (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def resend_workspace_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> WorkspaceInvitationResponse:
    invitation = InvitationService(email_sender=email_sender).resend_invitation(
        db,
        workspace=ctx.workspace,
        invitation_id=invitation_id,
        actor_user_id=ctx.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return _to_invitation_response(invitation)


@router.delete(
    "/{workspace_id}/invitations/{invitation_id}",
    response_model=MessageResponse,
    summary="Revoke a workspace invitation (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def revoke_workspace_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> MessageResponse:
    InvitationService().revoke_invitation(
        db,
        workspace_id=ctx.workspace.id,
        invitation_id=invitation_id,
        actor_user_id=ctx.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return MessageResponse(message="Invitation revoked successfully.")


@router.get(
    "/{workspace_id}/audit-logs",
    response_model=PaginatedAuditLogsResponse,
    summary="List workspace-scoped security audit logs (Workspace Admin only)",
    responses=WORKSPACE_ERROR_RESPONSES,
)
def list_workspace_audit_logs(
    event_type: str | None = Query(default=None, max_length=100),
    actor_user_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(
        require_workspace_roles(WorkspaceRole.WORKSPACE_ADMIN)
    ),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogsResponse:
    logs, total = WorkspaceService().list_audit_logs(
        db,
        workspace_id=ctx.workspace.id,
        event_type=event_type,
        actor_user_id=actor_user_id,
        limit=limit,
        offset=offset,
    )
    items = [
        AdminAuditLogResponse(
            id=entry.id,
            actor_user_id=entry.actor_user_id,
            event_type=entry.event_type,
            target_type=entry.target_type,
            target_id=entry.target_id,
            metadata_json=entry.metadata_json,
            correlation_id=entry.correlation_id,
            ip_address=entry.ip_address,
            created_at=entry.created_at,
        )
        for entry in logs
    ]
    return PaginatedAuditLogsResponse(
        items=items, total=total, limit=limit, offset=offset
    )
