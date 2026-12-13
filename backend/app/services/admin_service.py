"""Platform-level Super Admin service layer."""

from datetime import datetime, timezone
import re
import secrets
import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
)
from app.core.security import hash_password
from app.models.audit_log import SecurityAuditLog
from app.models.membership import WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.audit_repo import AuditRepository
from app.repositories.membership_repo import MembershipRepository
from app.repositories.session_repo import SessionRepository
from app.repositories.user_repo import UserRepository
from app.repositories.workspace_repo import WorkspaceRepository

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned or f"ws-{secrets.token_hex(4)}"


class AdminService:
    """Coordinates Super Admin platform user, workspace, and audit operations."""

    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        workspace_repo: WorkspaceRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        session_repo: SessionRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._workspace_repo = workspace_repo or WorkspaceRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._session_repo = session_repo or SessionRepository()
        self._audit_repo = audit_repo or AuditRepository()

    def list_workspaces(
        self,
        db: Session,
        *,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[Workspace, int]], int]:
        return self._workspace_repo.list_all_paginated(
            db, is_active=is_active, limit=limit, offset=offset
        )

    def create_workspace(
        self,
        db: Session,
        *,
        name: str,
        slug: str | None,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> Workspace:
        resolved_slug = slug.strip().lower() if slug else _slugify(name)
        if not _SLUG_PATTERN.match(resolved_slug):
            raise BadRequestException(
                "Workspace slug must contain lowercase letters, numbers, and hyphens only.",
                code="INVALID_WORKSPACE_SLUG",
            )

        if self._workspace_repo.get_by_slug(db, resolved_slug) is not None:
            raise ConflictException(
                "Workspace slug already exists.",
                code="WORKSPACE_SLUG_EXISTS",
            )

        workspace = self._workspace_repo.create(
            db,
            name=name.strip(),
            slug=resolved_slug,
            created_by_user_id=actor_user_id,
        )
        # Platform-level audit log (workspace_id=None so it is visible on /admin/audit-logs)
        self._audit_repo.record_event(
            db,
            event_type="admin.workspace_created",
            actor_user_id=actor_user_id,
            workspace_id=None,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata_json={"slug": workspace.slug},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(workspace)
        return workspace

    def update_workspace_status(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        is_active: bool,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> tuple[Workspace, int]:
        workspace = self._workspace_repo.get_by_id(db, workspace_id)
        if workspace is None:
            raise NotFoundException("Workspace was not found.")

        now = _utc_now()
        self._workspace_repo.set_active_status(
            db, workspace, is_active=is_active, changed_at=now
        )
        event_type = (
            "admin.workspace_reactivated" if is_active else "admin.workspace_suspended"
        )
        self._audit_repo.record_event(
            db,
            event_type=event_type,
            actor_user_id=actor_user_id,
            workspace_id=None,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata_json={"is_active": is_active},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(workspace)

        members = self._membership_repo.list_by_workspace(db, workspace.id)
        return workspace, len(members)

    def list_users(
        self,
        db: Session,
        *,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        return self._user_repo.list_paginated(
            db, is_active=is_active, search=search, limit=limit, offset=offset
        )

    def create_user(
        self,
        db: Session,
        *,
        username: str,
        email: str,
        full_name: str,
        initial_password: str | None,
        is_super_admin: bool,
        workspace_id: uuid.UUID | None,
        workspace_role: WorkspaceRole | None,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> tuple[User, str | None]:
        if (workspace_id is None) != (workspace_role is None):
            raise BadRequestException(
                "Both workspace_id and workspace_role must be provided together.",
                code="INVALID_WORKSPACE_ASSIGNMENT",
            )

        normalized_username = username.strip().lower()
        normalized_email = email.strip().lower()

        if self._user_repo.get_by_username(db, normalized_username) is not None:
            raise ConflictException(
                "Username already exists.",
                code="USERNAME_EXISTS",
            )
        if self._user_repo.get_by_email(db, normalized_email) is not None:
            raise ConflictException(
                "Email already exists.",
                code="EMAIL_EXISTS",
            )

        target_workspace: Workspace | None = None
        if workspace_id is not None:
            target_workspace = self._workspace_repo.get_by_id(db, workspace_id)
            if target_workspace is None:
                raise NotFoundException("Assigned workspace was not found.")
            if not target_workspace.is_active:
                raise ConflictException(
                    "Cannot assign a user to a suspended workspace.",
                    code="WORKSPACE_INACTIVE",
                )

        generated_temp: str | None = None
        raw_password = initial_password
        if raw_password is None:
            generated_temp = secrets.token_urlsafe(16)
            raw_password = generated_temp

        user = self._user_repo.create(
            db,
            username=normalized_username,
            email=normalized_email,
            full_name=full_name,
            password_hash=hash_password(raw_password),
            is_super_admin=is_super_admin,
            must_change_password=True,
        )

        if target_workspace is not None and workspace_role is not None:
            self._membership_repo.create_or_reactivate(
                db,
                workspace_id=target_workspace.id,
                user_id=user.id,
                role=workspace_role,
            )

        self._audit_repo.record_event(
            db,
            event_type="admin.user_created",
            actor_user_id=actor_user_id,
            workspace_id=None,
            target_type="user",
            target_id=str(user.id),
            metadata_json={"is_super_admin": is_super_admin},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(user)
        return user, generated_temp

    def update_user_status(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        is_active: bool,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> User:
        if not is_active and user_id == actor_user_id:
            raise ConflictException(
                "Administrators cannot deactivate their own account.",
                code="CANNOT_DEACTIVATE_SELF",
            )

        user = self._user_repo.get_by_id(db, user_id)
        if user is None:
            raise NotFoundException("User was not found.")

        self._user_repo.set_active_status(db, user, is_active=is_active)
        revoked_sessions = 0
        if not is_active:
            revoked_sessions = self._session_repo.revoke_all_for_user(
                db, user.id, _utc_now()
            )

        event_type = "admin.user_activated" if is_active else "admin.user_deactivated"
        self._audit_repo.record_event(
            db,
            event_type=event_type,
            actor_user_id=actor_user_id,
            workspace_id=None,
            target_type="user",
            target_id=str(user.id),
            metadata_json={
                "is_active": is_active,
                "revoked_sessions": revoked_sessions,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(user)
        return user

    def list_platform_audit_logs(
        self,
        db: Session,
        *,
        event_type: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SecurityAuditLog], int]:
        return self._audit_repo.list_platform_paginated(
            db,
            event_type=event_type,
            actor_user_id=actor_user_id,
            limit=limit,
            offset=offset,
        )
