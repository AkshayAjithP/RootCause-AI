"""Version 1 platform administration endpoints (/api/v1/admin, Super Admin only)."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, require_super_admin
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.schemas.admin import (
    AdminAuditLogResponse,
    AdminStatusUpdateRequest,
    AdminUserCreatedResponse,
    AdminUserCreateRequest,
    AdminUserResponse,
    AdminWorkspaceCreateRequest,
    AdminWorkspaceResponse,
    PaginatedAdminUsersResponse,
    PaginatedAdminWorkspacesResponse,
    PaginatedAuditLogsResponse,
)
from app.schemas.error import ErrorResponse
from app.services.admin_service import AdminService

router = APIRouter(
    prefix="/admin",
    tags=["Platform Administration"],
    dependencies=[Depends(require_super_admin)],
)

ADMIN_ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Authentication required."},
    403: {"model": ErrorResponse, "description": "Super Admin privileges required."},
    404: {"model": ErrorResponse, "description": "Resource not found."},
    409: {"model": ErrorResponse, "description": "Resource conflict."},
}


def _correlation_id(request: Request) -> str | None:
    val = getattr(request.state, "correlation_id", None)
    return val if isinstance(val, str) else None


def _to_admin_user_response(user) -> AdminUserResponse:
    return AdminUserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_super_admin=user.is_super_admin,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.get(
    "/workspaces",
    response_model=PaginatedAdminWorkspacesResponse,
    summary="List platform workspace metadata (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def list_platform_workspaces(
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedAdminWorkspacesResponse:
    rows, total = AdminService().list_workspaces(
        db, is_active=is_active, limit=limit, offset=offset
    )
    items = [
        AdminWorkspaceResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            is_active=ws.is_active,
            deactivated_at=ws.deactivated_at,
            active_member_count=member_count,
            created_at=ws.created_at,
            updated_at=ws.updated_at,
        )
        for ws, member_count in rows
    ]
    return PaginatedAdminWorkspacesResponse(
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "/workspaces",
    response_model=AdminWorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a workspace (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def create_platform_workspace(
    payload: AdminWorkspaceCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> AdminWorkspaceResponse:
    ws = AdminService().create_workspace(
        db,
        name=payload.name,
        slug=payload.slug,
        actor_user_id=principal.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return AdminWorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        is_active=ws.is_active,
        deactivated_at=ws.deactivated_at,
        active_member_count=0,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.patch(
    "/workspaces/{workspace_id}/status",
    response_model=AdminWorkspaceResponse,
    summary="Suspend or reactivate a workspace (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def update_platform_workspace_status(
    workspace_id: uuid.UUID,
    payload: AdminStatusUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> AdminWorkspaceResponse:
    ws, member_count = AdminService().update_workspace_status(
        db,
        workspace_id=workspace_id,
        is_active=payload.is_active,
        actor_user_id=principal.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return AdminWorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        is_active=ws.is_active,
        deactivated_at=ws.deactivated_at,
        active_member_count=member_count,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.get(
    "/users",
    response_model=PaginatedAdminUsersResponse,
    summary="List platform users (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def list_platform_users(
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedAdminUsersResponse:
    users, total = AdminService().list_users(
        db, is_active=is_active, search=search, limit=limit, offset=offset
    )
    return PaginatedAdminUsersResponse(
        items=[_to_admin_user_response(u) for u in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/users",
    response_model=AdminUserCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a platform user account (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def create_platform_user(
    payload: AdminUserCreateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> AdminUserCreatedResponse:
    user, temp_password = AdminService().create_user(
        db,
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        initial_password=payload.initial_password,
        is_super_admin=payload.is_super_admin,
        workspace_id=payload.workspace_id,
        workspace_role=payload.workspace_role,
        actor_user_id=principal.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return AdminUserCreatedResponse(
        user=_to_admin_user_response(user),
        temporary_password=temp_password,
    )


@router.patch(
    "/users/{user_id}/status",
    response_model=AdminUserResponse,
    summary="Activate or deactivate a platform user (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def update_platform_user_status(
    user_id: uuid.UUID,
    payload: AdminStatusUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    user = AdminService().update_user_status(
        db,
        user_id=user_id,
        is_active=payload.is_active,
        actor_user_id=principal.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    return _to_admin_user_response(user)


@router.get(
    "/audit-logs",
    response_model=PaginatedAuditLogsResponse,
    summary="List platform-level security audit logs (Super Admin only)",
    responses=ADMIN_ERROR_RESPONSES,
)
def list_platform_audit_logs(
    event_type: str | None = Query(default=None, max_length=100),
    actor_user_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogsResponse:
    logs, total = AdminService().list_platform_audit_logs(
        db,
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
