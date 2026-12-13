"""Data-access repository for WorkspaceInvitation entities."""

from datetime import datetime
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.invitation import WorkspaceInvitation
from app.models.membership import WorkspaceRole


class InvitationRepository:
    """Encapsulates persistence queries and row locking for workspace invitations."""

    def get_by_workspace_and_id_for_update(
        self, db: Session, workspace_id: uuid.UUID, invitation_id: uuid.UUID
    ) -> WorkspaceInvitation | None:
        stmt = (
            select(WorkspaceInvitation)
            .where(
                WorkspaceInvitation.id == invitation_id,
                WorkspaceInvitation.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_by_token_hash_for_update(
        self, db: Session, token_hash: str
    ) -> WorkspaceInvitation | None:
        stmt = (
            select(WorkspaceInvitation)
            .where(WorkspaceInvitation.token_hash == token_hash)
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_pending_by_workspace_and_email(
        self,
        db: Session,
        workspace_id: uuid.UUID,
        invited_email: str,
        now: datetime,
    ) -> WorkspaceInvitation | None:
        normalized = invited_email.strip().lower()
        stmt = select(WorkspaceInvitation).where(
            WorkspaceInvitation.workspace_id == workspace_id,
            func.lower(WorkspaceInvitation.invited_email) == normalized,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > now,
        )
        return db.scalar(stmt)

    def list_by_workspace(
        self, db: Session, workspace_id: uuid.UUID
    ) -> list[WorkspaceInvitation]:
        stmt = (
            select(WorkspaceInvitation)
            .where(WorkspaceInvitation.workspace_id == workspace_id)
            .order_by(WorkspaceInvitation.created_at.desc())
        )
        return list(db.scalars(stmt).all())

    def create(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invited_email: str,
        role: WorkspaceRole,
        token_hash: str,
        invited_by_user_id: uuid.UUID,
        expires_at: datetime,
    ) -> WorkspaceInvitation:
        invitation = WorkspaceInvitation(
            workspace_id=workspace_id,
            invited_email=invited_email.strip().lower(),
            role=role,
            token_hash=token_hash,
            invited_by_user_id=invited_by_user_id,
            expires_at=expires_at,
        )
        db.add(invitation)
        db.flush()
        return invitation

    def refresh_token_and_expiry(
        self,
        db: Session,
        invitation: WorkspaceInvitation,
        *,
        token_hash: str,
        expires_at: datetime,
    ) -> WorkspaceInvitation:
        invitation.token_hash = token_hash
        invitation.expires_at = expires_at
        db.add(invitation)
        return invitation

    def mark_accepted(
        self, db: Session, invitation: WorkspaceInvitation, accepted_at: datetime
    ) -> WorkspaceInvitation:
        invitation.accepted_at = accepted_at
        db.add(invitation)
        return invitation

    def mark_revoked(
        self, db: Session, invitation: WorkspaceInvitation, revoked_at: datetime
    ) -> WorkspaceInvitation:
        invitation.revoked_at = revoked_at
        db.add(invitation)
        return invitation
