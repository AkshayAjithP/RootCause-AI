"""Pydantic v2 request and response schemas for authentication endpoints."""

from typing import Literal
import uuid

from pydantic import BaseModel, Field

from app.models.membership import WorkspaceRole


class LoginRequest(BaseModel):
    """Login credentials accepting username or email."""

    identifier: str = Field(..., min_length=1, max_length=320)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    """Password change payload (mandatory on first login or voluntary)."""

    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=10, max_length=256)


class ForgotPasswordRequest(BaseModel):
    """Password reset request payload."""

    email: str = Field(..., min_length=3, max_length=320)


class ResetPasswordRequest(BaseModel):
    """Password reset confirmation payload."""

    token: str = Field(..., min_length=1, max_length=512)
    new_password: str = Field(..., min_length=10, max_length=256)


class AuthenticatedUserSummary(BaseModel):
    """Safe user profile fields exposed in authentication responses."""

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    is_super_admin: bool


class AuthTokenResponse(BaseModel):
    """Access-token response returned on login and refresh."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    must_change_password: bool
    user: AuthenticatedUserSummary


class UserWorkspaceMembershipSummary(BaseModel):
    """Active workspace membership summary for the authenticated user."""

    workspace_id: uuid.UUID
    workspace_name: str
    workspace_slug: str
    role: WorkspaceRole


class CurrentUserResponse(BaseModel):
    """Response for GET /api/v1/auth/me."""

    user: AuthenticatedUserSummary
    must_change_password: bool
    memberships: list[UserWorkspaceMembershipSummary]


class MessageResponse(BaseModel):
    """Generic safe message response."""

    message: str
