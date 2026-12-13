"""Pydantic v2 schemas for workspaces, memberships, and invitations."""

from datetime import datetime
import re
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.membership import WorkspaceRole

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_and_validate_email(value: str) -> str:
    """Trim, lowercase, and validate basic email structure without external deps."""
    normalized = value.strip().lower()
    if len(normalized) < 3 or len(normalized) > 320 or not _EMAIL_PATTERN.match(normalized):
        raise ValueError("Invalid email address format.")
    local_part, domain = normalized.split("@", 1)
    if (
        not local_part
        or domain.startswith(".")
        or domain.endswith(".")
        or ".." in domain
    ):
        raise ValueError("Invalid email address format.")
    return normalized


class WorkspaceUpdateRequest(BaseModel):
    """Update workspace metadata (Workspace Admin only)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=150)


class MembershipRoleUpdateRequest(BaseModel):
    """Update a workspace member's role."""

    model_config = ConfigDict(extra="forbid")

    role: WorkspaceRole


class InvitationCreateRequest(BaseModel):
    """Create a workspace invitation."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=320)
    role: WorkspaceRole

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_and_validate_email(value)


class InvitationAcceptRequest(BaseModel):
    """Accept a workspace invitation using the secret token."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=1, max_length=512)


class WorkspaceMembershipSummaryResponse(BaseModel):
    """Workspace summary paired with the authenticated user's role."""

    workspace_id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    role: WorkspaceRole
    created_at: datetime


class WorkspaceDetailResponse(BaseModel):
    """Detailed workspace representation for active members."""

    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    role: WorkspaceRole
    created_at: datetime
    updated_at: datetime


class WorkspaceMemberResponse(BaseModel):
    """Workspace member profile and workspace role."""

    id: uuid.UUID
    user_id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: WorkspaceRole
    is_active: bool
    created_at: datetime


InvitationStatus = Literal["pending", "accepted", "revoked", "expired"]


class WorkspaceInvitationResponse(BaseModel):
    """Workspace invitation metadata (never includes raw invitation token)."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    invited_email: str
    role: WorkspaceRole
    status: InvitationStatus
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
