"""Workspace and membership management service layer."""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException, NotFoundException
from app.models.audit_log import SecurityAuditLog
from app.models.membership import WorkspaceMembership, WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.audit_repo import AuditRepository
from app.repositories.membership_repo import MembershipRepository
from app.repositories.workspace_repo import WorkspaceRepository


class WorkspaceService:
    """Coordinates workspace metadata, member listing, and role/removal rules."""

    def __init__(
        self,
        *,
        workspace_repo: WorkspaceRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._workspace_repo = workspace_repo or WorkspaceRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._audit_repo = audit_repo or AuditRepository()

    def list_user_workspaces(
        self, db: Session, user_id: uuid.UUID
    ) -> list[tuple[Workspace, WorkspaceMembership]]:
        return self._workspace_repo.list_for_user(db, user_id)

    def list_audit_logs(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        event_type: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SecurityAuditLog], int]:
        return self._audit_repo.list_workspace_paginated(
            db,
            workspace_id=workspace_id,
            event_type=event_type,
            actor_user_id=actor_user_id,
            limit=limit,
            offset=offset,
        )

    def update_workspace_name(
        self,
        db: Session,
        *,
        workspace: Workspace,
        actor_user_id: uuid.UUID,
        name: str,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> Workspace:
        cleaned = name.strip()
        self._workspace_repo.update_name(db, workspace, cleaned)
        self._audit_repo.record_event(
            db,
            event_type="workspace.updated",
            actor_user_id=actor_user_id,
            workspace_id=workspace.id,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata_json={"name": cleaned},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(workspace)
        return workspace

    def list_members(
        self, db: Session, workspace_id: uuid.UUID
    ) -> list[tuple[WorkspaceMembership, User]]:
        return self._membership_repo.list_by_workspace(db, workspace_id)

    def update_member_role(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        member_id: uuid.UUID,
        new_role: WorkspaceRole,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> tuple[WorkspaceMembership, User]:
        # Deterministic lock order: workspace row -> active workspace_admin rows
        self._workspace_repo.get_by_id_for_update(db, workspace_id)
        active_admins = self._membership_repo.lock_active_admins(db, workspace_id)

        membership = self._membership_repo.get_by_workspace_and_id(
            db, workspace_id, member_id
        )
        if membership is None or not membership.is_active:
            raise NotFoundException("Workspace membership was not found.")

        if (
            membership.role == WorkspaceRole.WORKSPACE_ADMIN
            and new_role != WorkspaceRole.WORKSPACE_ADMIN
            and len(active_admins) <= 1
        ):
            raise ConflictException(
                "Cannot demote the last active workspace administrator.",
                code="LAST_ADMIN_REQUIRED",
            )

        previous_role = membership.role
        self._membership_repo.update_role(db, membership, new_role)
        self._audit_repo.record_event(
            db,
            event_type="membership.role_updated",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="workspace_membership",
            target_id=str(membership.id),
            metadata_json={
                "user_id": str(membership.user_id),
                "previous_role": previous_role.value,
                "new_role": new_role.value,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(membership)
        user = db.get(User, membership.user_id)
        assert user is not None
        return membership, user

    def remove_member(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        member_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        # Deterministic lock order: workspace row -> active workspace_admin rows
        self._workspace_repo.get_by_id_for_update(db, workspace_id)
        active_admins = self._membership_repo.lock_active_admins(db, workspace_id)

        membership = self._membership_repo.get_by_workspace_and_id(
            db, workspace_id, member_id
        )
        if membership is None or not membership.is_active:
            raise NotFoundException("Workspace membership was not found.")

        if (
            membership.role == WorkspaceRole.WORKSPACE_ADMIN
            and len(active_admins) <= 1
        ):
            raise ConflictException(
                "Cannot remove the last active workspace administrator.",
                code="LAST_ADMIN_REQUIRED",
            )

        self._membership_repo.deactivate(db, membership)
        self._audit_repo.record_event(
            db,
            event_type="membership.removed",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="workspace_membership",
            target_id=str(membership.id),
            metadata_json={
                "user_id": str(membership.user_id),
                "role": membership.role.value,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
