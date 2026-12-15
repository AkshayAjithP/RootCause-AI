"""Pydantic v2 schemas for platform-level Super Admin endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.membership import WorkspaceRole
from app.schemas.workspace import normalize_and_validate_email


class AdminWorkspaceCreateRequest(BaseModel):
    """Create a platform workspace (Super Admin only)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=150)
    slug: str | None = Field(default=None, min_length=2, max_length=80)


class AdminStatusUpdateRequest(BaseModel):
    """Activate or suspend/deactivate a platform user or workspace."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class AdminUserCreateRequest(BaseModel):
    """Provision a platform user account (Super Admin only)."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=3, max_length=320)
    full_name: str = Field(..., min_length=1, max_length=150)
    initial_password: str | None = Field(default=None, min_length=10, max_length=256)
    is_super_admin: bool = False
    workspace_id: uuid.UUID | None = None
    workspace_role: WorkspaceRole | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_and_validate_email(value)


class AdminWorkspaceResponse(BaseModel):
    """Platform workspace metadata only (no financial data or member lists)."""

    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    deactivated_at: datetime | None
    active_member_count: int
    created_at: datetime
    updated_at: datetime


class PaginatedAdminWorkspacesResponse(BaseModel):
    """Paginated platform workspace listing."""

    items: list[AdminWorkspaceResponse]
    total: int
    limit: int
    offset: int


class AdminUserResponse(BaseModel):
    """Platform user representation (never includes password_hash)."""

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    is_active: bool
    is_super_admin: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdminUserCreatedResponse(BaseModel):
    """Response for POST /api/v1/admin/users."""

    user: AdminUserResponse
    temporary_password: str | None = None


class PaginatedAdminUsersResponse(BaseModel):
    """Paginated platform user listing."""

    items: list[AdminUserResponse]
    total: int
    limit: int
    offset: int


class AdminAuditLogResponse(BaseModel):
    """Platform-level security audit log record."""

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    event_type: str
    target_type: str | None
    target_id: str | None
    metadata_json: dict[str, Any] | None
    correlation_id: str | None
    ip_address: str | None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    """Paginated platform security audit log listing."""

    items: list[AdminAuditLogResponse]
    total: int
    limit: int
    offset: int
