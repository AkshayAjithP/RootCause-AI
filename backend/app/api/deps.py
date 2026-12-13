"""FastAPI authentication, workspace-isolation, RBAC, and CSRF dependencies."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    ForbiddenException,
    UnauthorizedException,
)
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.auth_session import AuthSession
from app.models.membership import WorkspaceMembership, WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.session_repo import SessionRepository
from app.repositories.user_repo import UserRepository
from app.services.email_service import DevLogEmailSender, EmailSender

_bearer_scheme = HTTPBearer(auto_error=False)
_REQUIRED_CSRF_HEADER_VALUE = "RootCauseUI"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Authenticated user and active session context."""

    user: User
    session: AuthSession


@dataclass(frozen=True)
class WorkspaceContext:
    """Verified user, active workspace, and active workspace membership."""

    user: User
    session: AuthSession
    workspace: Workspace
    membership: WorkspaceMembership


def verify_cookie_csrf(
    request: Request,
    x_requested_with: str | None = Header(default=None, alias="X-Requested-With"),
    origin: str | None = Header(default=None, alias="Origin"),
) -> None:
    """Enforce custom header and strict Origin allowlist on cookie-auth endpoints."""
    if x_requested_with != _REQUIRED_CSRF_HEADER_VALUE:
        raise ForbiddenException(
            "Missing or invalid CSRF protection header.",
            code="CSRF_VALIDATION_FAILED",
        )

    settings = get_settings()
    if not origin or origin.strip() not in settings.CORS_ORIGINS:
        raise ForbiddenException(
            "Missing or untrusted request origin.",
            code="ORIGIN_NOT_ALLOWED",
        )
    _ = request


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    """Validate Bearer JWT, active AuthSession, and active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedException("Missing or invalid authorization credentials.")

    settings = get_settings()
    claims = decode_access_token(credentials.credentials, settings=settings)

    session_record = SessionRepository().get_by_id(db, claims.session_id)
    now = _utc_now()
    if (
        session_record is None
        or session_record.user_id != claims.user_id
        or session_record.revoked_at is not None
        or _as_utc(session_record.expires_at) <= now
    ):
        raise UnauthorizedException("Authentication session is invalid or expired.")

    user = UserRepository().get_by_id(db, claims.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedException("User account is inactive or unavailable.")

    return AuthenticatedPrincipal(user=user, session=session_record)


def get_current_active_user(
    principal: AuthenticatedPrincipal = Depends(get_current_user),
) -> AuthenticatedPrincipal:
    """Enforce mandatory first-login password change before protected resource access."""
    if principal.user.must_change_password:
        raise ForbiddenException(
            "Password change is required before accessing this resource.",
            code="PASSWORD_CHANGE_REQUIRED",
        )
    return principal


def _parse_workspace_uuid(raw_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id.strip())
    except (ValueError, AttributeError) as exc:
        raise BadRequestException(
            "Invalid workspace ID format.",
            code="INVALID_WORKSPACE_ID",
        ) from exc


def get_workspace_context(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
) -> WorkspaceContext:
    """Resolve and strictly verify workspace membership (never bypassed by Super Admin)."""
    raw_path_id = request.path_params.get("workspace_id")
    path_uuid = _parse_workspace_uuid(str(raw_path_id)) if raw_path_id is not None else None
    header_uuid = _parse_workspace_uuid(x_workspace_id) if x_workspace_id is not None else None

    if path_uuid is not None and header_uuid is not None and path_uuid != header_uuid:
        raise BadRequestException(
            "Conflicting workspace IDs provided in path and X-Workspace-ID header.",
            code="WORKSPACE_ID_MISMATCH",
        )

    target_workspace_id = path_uuid or header_uuid
    if target_workspace_id is None:
        raise BadRequestException(
            "Workspace ID is required.",
            code="WORKSPACE_ID_REQUIRED",
        )

    workspace = db.get(Workspace, target_workspace_id)
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == target_workspace_id,
            WorkspaceMembership.user_id == principal.user.id,
            WorkspaceMembership.is_active.is_(True),
        )
    )

    # Super Admin must NEVER bypass explicit workspace membership
    if workspace is None or membership is None:
        raise ForbiddenException(
            "You do not have access to this workspace.",
            code="WORKSPACE_ACCESS_DENIED",
        )

    if not workspace.is_active:
        raise ForbiddenException(
            "Workspace is inactive.",
            code="WORKSPACE_INACTIVE",
        )

    return WorkspaceContext(
        user=principal.user,
        session=principal.session,
        workspace=workspace,
        membership=membership,
    )


def require_workspace_roles(
    *allowed_roles: WorkspaceRole,
) -> Callable[[WorkspaceContext], WorkspaceContext]:
    """Require the authenticated member to hold one of the allowed workspace roles."""
    allowed_set = frozenset(allowed_roles)

    def _check_role(
        ctx: WorkspaceContext = Depends(get_workspace_context),
    ) -> WorkspaceContext:
        if ctx.membership.role not in allowed_set:
            raise ForbiddenException(
                "Insufficient workspace permissions for this action.",
                code="INSUFFICIENT_WORKSPACE_ROLE",
            )
        return ctx

    return _check_role


def get_email_sender() -> EmailSender:
    """Dependency provider for transactional email dispatch."""
    return DevLogEmailSender()


def require_super_admin(
    principal: AuthenticatedPrincipal = Depends(get_current_active_user),
) -> AuthenticatedPrincipal:
    """Require an active platform Super Admin (for platform admin routes only)."""
    if not principal.user.is_super_admin:
        raise ForbiddenException(
            "Platform administrator privileges are required.",
            code="SUPER_ADMIN_REQUIRED",
        )
    return principal
