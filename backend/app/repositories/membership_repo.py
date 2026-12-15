"""Data-access repository for WorkspaceMembership entities."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.membership import WorkspaceMembership, WorkspaceRole
from app.models.user import User


class MembershipRepository:
    """Encapsulates persistence queries and row locking for workspace memberships."""

    def get_by_id(
        self, db: Session, membership_id: uuid.UUID
    ) -> WorkspaceMembership | None:
        return db.get(WorkspaceMembership, membership_id)

    def get_by_workspace_and_id(
        self, db: Session, workspace_id: uuid.UUID, membership_id: uuid.UUID
    ) -> WorkspaceMembership | None:
        stmt = select(WorkspaceMembership).where(
            WorkspaceMembership.id == membership_id,
            WorkspaceMembership.workspace_id == workspace_id,
        )
        return db.scalar(stmt)

    def get_by_workspace_and_user(
        self, db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> WorkspaceMembership | None:
        stmt = select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
        return db.scalar(stmt)

    def list_by_workspace(
        self, db: Session, workspace_id: uuid.UUID
    ) -> list[tuple[WorkspaceMembership, User]]:
        stmt = (
            select(WorkspaceMembership, User)
            .join(User, WorkspaceMembership.user_id == User.id)
            .where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.is_active.is_(True),
                User.is_active.is_(True),
            )
            .order_by(User.full_name.asc(), User.username.asc())
        )
        return list(db.execute(stmt).all())

    def lock_active_admins(
        self, db: Session, workspace_id: uuid.UUID
    ) -> list[WorkspaceMembership]:
        """Lock all active workspace_admin rows in deterministic order."""
        stmt = (
            select(WorkspaceMembership)
            .where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.role == WorkspaceRole.WORKSPACE_ADMIN,
                WorkspaceMembership.is_active.is_(True),
            )
            .order_by(WorkspaceMembership.id.asc())
            .with_for_update()
        )
        return list(db.scalars(stmt).all())

    def create_or_reactivate(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        role: WorkspaceRole,
    ) -> tuple[WorkspaceMembership, bool]:
        """Create a membership or reactivate an existing inactive one.

        Returns (membership, was_reactivated).
        """
        existing = self.get_by_workspace_and_user(db, workspace_id, user_id)
        if existing is not None:
            existing.is_active = True
            existing.role = role
            db.add(existing)
            db.flush()
            return existing, True

        membership = WorkspaceMembership(
            workspace_id=workspace_id,
            user_id=user_id,
            role=role,
            is_active=True,
        )
        db.add(membership)
        db.flush()
        return membership, False

    def update_role(
        self,
        db: Session,
        membership: WorkspaceMembership,
        role: WorkspaceRole,
    ) -> WorkspaceMembership:
        membership.role = role
        db.add(membership)
        return membership

    def deactivate(
        self, db: Session, membership: WorkspaceMembership
    ) -> WorkspaceMembership:
        membership.is_active = False
        db.add(membership)
        return membership
