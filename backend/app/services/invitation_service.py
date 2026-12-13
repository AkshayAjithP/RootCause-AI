"""Workspace invitation lifecycle service."""

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.core.security import generate_invitation_token, hash_token
from app.models.invitation import WorkspaceInvitation
from app.models.membership import WorkspaceMembership, WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.audit_repo import AuditRepository
from app.repositories.invitation_repo import InvitationRepository
from app.repositories.membership_repo import MembershipRepository
from app.repositories.user_repo import UserRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.email_service import DevLogEmailSender, EmailSender


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class InvitationService:
    """Coordinates creation, resending, revocation, and acceptance of invitations."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        invitation_repo: InvitationRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        workspace_repo: WorkspaceRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        email_sender: EmailSender | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._invitation_repo = invitation_repo or InvitationRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._workspace_repo = workspace_repo or WorkspaceRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._email_sender = email_sender or DevLogEmailSender()

    def _build_invitation_url(self, raw_token: str) -> str:
        base = self._settings.FRONTEND_BASE_URL.rstrip("/")
        return f"{base}/accept-invitation?token={raw_token}"

    def list_invitations(
        self, db: Session, workspace_id: uuid.UUID
    ) -> list[WorkspaceInvitation]:
        return self._invitation_repo.list_by_workspace(db, workspace_id)

    def create_invitation(
        self,
        db: Session,
        *,
        workspace: Workspace,
        invited_email: str,
        role: WorkspaceRole,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> WorkspaceInvitation:
        normalized_email = invited_email.strip().lower()
        now = _utc_now()

        # Parent-first lock prevents concurrent duplicate pending invitations
        locked_workspace = self._workspace_repo.get_by_id_for_update(db, workspace.id)
        if locked_workspace is None or not locked_workspace.is_active:
            raise ForbiddenException(
                "Workspace is inactive.",
                code="WORKSPACE_INACTIVE",
            )

        existing_user = self._user_repo.get_by_email(db, normalized_email)
        if existing_user is not None:
            existing_membership = self._membership_repo.get_by_workspace_and_user(
                db, workspace.id, existing_user.id
            )
            if existing_membership is not None and existing_membership.is_active:
                raise ConflictException(
                    "User is already an active member of this workspace.",
                    code="MEMBERSHIP_EXISTS",
                )

        pending = self._invitation_repo.get_pending_by_workspace_and_email(
            db, workspace.id, normalized_email, now
        )
        if pending is not None:
            raise ConflictException(
                "A pending invitation already exists for this email.",
                code="INVITATION_ALREADY_PENDING",
            )

        raw_token = generate_invitation_token()
        expires_at = now + timedelta(days=self._settings.INVITATION_EXPIRE_DAYS)
        invitation = self._invitation_repo.create(
            db,
            workspace_id=workspace.id,
            invited_email=normalized_email,
            role=role,
            token_hash=hash_token(raw_token),
            invited_by_user_id=actor_user_id,
            expires_at=expires_at,
        )
        self._audit_repo.record_event(
            db,
            event_type="invitation.created",
            actor_user_id=actor_user_id,
            workspace_id=workspace.id,
            target_type="workspace_invitation",
            target_id=str(invitation.id),
            metadata_json={"role": role.value},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(invitation)

        self._email_sender.send_workspace_invitation_email(
            to_email=normalized_email,
            workspace_name=workspace.name,
            invitation_url=self._build_invitation_url(raw_token),
        )
        return invitation

    def resend_invitation(
        self,
        db: Session,
        *,
        workspace: Workspace,
        invitation_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> WorkspaceInvitation:
        invitation = self._invitation_repo.get_by_workspace_and_id_for_update(
            db, workspace.id, invitation_id
        )
        if invitation is None:
            raise NotFoundException("Workspace invitation was not found.")

        if invitation.accepted_at is not None:
            raise ConflictException(
                "Cannot resend an already accepted invitation.",
                code="INVITATION_ALREADY_ACCEPTED",
            )
        if invitation.revoked_at is not None:
            raise ConflictException(
                "Cannot resend a revoked invitation.",
                code="INVITATION_REVOKED",
            )

        now = _utc_now()
        raw_token = generate_invitation_token()
        expires_at = now + timedelta(days=self._settings.INVITATION_EXPIRE_DAYS)
        self._invitation_repo.refresh_token_and_expiry(
            db,
            invitation,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        self._audit_repo.record_event(
            db,
            event_type="invitation.resent",
            actor_user_id=actor_user_id,
            workspace_id=workspace.id,
            target_type="workspace_invitation",
            target_id=str(invitation.id),
            metadata_json={"role": invitation.role.value},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(invitation)

        self._email_sender.send_workspace_invitation_email(
            to_email=invitation.invited_email,
            workspace_name=workspace.name,
            invitation_url=self._build_invitation_url(raw_token),
        )
        return invitation

    def revoke_invitation(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        invitation_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        invitation = self._invitation_repo.get_by_workspace_and_id_for_update(
            db, workspace_id, invitation_id
        )
        if invitation is None:
            raise NotFoundException("Workspace invitation was not found.")

        if invitation.accepted_at is not None:
            raise ConflictException(
                "Cannot revoke an already accepted invitation.",
                code="INVITATION_ALREADY_ACCEPTED",
            )
        if invitation.revoked_at is not None:
            raise ConflictException(
                "Invitation has already been revoked.",
                code="INVITATION_REVOKED",
            )

        now = _utc_now()
        self._invitation_repo.mark_revoked(db, invitation, now)
        self._audit_repo.record_event(
            db,
            event_type="invitation.revoked",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="workspace_invitation",
            target_id=str(invitation.id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

    def accept_invitation(
        self,
        db: Session,
        *,
        raw_token: str,
        current_user: User,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> tuple[Workspace, WorkspaceMembership]:
        now = _utc_now()
        invitation = self._invitation_repo.get_by_token_hash_for_update(
            db, hash_token(raw_token)
        )

        if (
            invitation is None
            or invitation.revoked_at is not None
            or invitation.accepted_at is not None
            or _as_utc(invitation.expires_at) <= now
        ):
            raise BadRequestException("Invitation token is invalid or expired.")

        if current_user.email.strip().lower() != invitation.invited_email.strip().lower():
            raise ForbiddenException(
                "Invitation email does not match the authenticated user.",
                code="INVITATION_EMAIL_MISMATCH",
            )

        workspace = self._workspace_repo.get_by_id(db, invitation.workspace_id)
        if workspace is None or not workspace.is_active:
            raise ForbiddenException(
                "Workspace is inactive.",
                code="WORKSPACE_INACTIVE",
            )

        existing = self._membership_repo.get_by_workspace_and_user(
            db, workspace.id, current_user.id
        )
        if existing is not None and existing.is_active:
            raise ConflictException(
                "User is already an active member of this workspace.",
                code="MEMBERSHIP_EXISTS",
            )

        membership, was_reactivated = self._membership_repo.create_or_reactivate(
            db,
            workspace_id=workspace.id,
            user_id=current_user.id,
            role=invitation.role,
        )
        self._invitation_repo.mark_accepted(db, invitation, now)
        self._audit_repo.record_event(
            db,
            event_type="invitation.accepted",
            actor_user_id=current_user.id,
            workspace_id=workspace.id,
            target_type="workspace_membership",
            target_id=str(membership.id),
            metadata_json={
                "role": invitation.role.value,
                "reactivated": was_reactivated,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(membership)
        return workspace, membership
