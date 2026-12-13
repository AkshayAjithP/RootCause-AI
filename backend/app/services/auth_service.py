"""Authentication, session rotation, and password-reset service layer."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestException, UnauthorizedException
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    generate_reset_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.auth_session import AuthSession
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.password_reset_repo import PasswordResetRepository
from app.repositories.session_repo import SessionRepository
from app.repositories.user_repo import UserRepository
from app.services.email_service import DevLogEmailSender, EmailSender


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass(frozen=True)
class IssuedTokens:
    """Result of a login or refresh operation."""

    access_token: str
    refresh_token: str
    session: AuthSession
    user: User


class AuthService:
    """Coordinates password verification, JWTs, refresh rotation, and password resets."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        user_repo: UserRepository | None = None,
        session_repo: SessionRepository | None = None,
        password_reset_repo: PasswordResetRepository | None = None,
        audit_repo: AuditRepository | None = None,
        email_sender: EmailSender | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._user_repo = user_repo or UserRepository()
        self._session_repo = session_repo or SessionRepository()
        self._password_reset_repo = password_reset_repo or PasswordResetRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._email_sender = email_sender or DevLogEmailSender()

    def authenticate_user(
        self,
        db: Session,
        *,
        identifier: str,
        password: str,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> User:
        """Verify credentials in constant time and rehash if parameters upgraded."""
        user = self._user_repo.get_by_login_identifier(db, identifier)
        if user is None:
            self._audit_repo.record_event(
                db,
                event_type="auth.login_failed",
                metadata_json={"reason": "user_not_found"},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            raise UnauthorizedException("Invalid username, email, or password.")

        is_valid, updated_hash = verify_password(password, user.password_hash)
        if not is_valid:
            self._audit_repo.record_event(
                db,
                event_type="auth.login_failed",
                actor_user_id=user.id,
                target_type="user",
                target_id=str(user.id),
                metadata_json={"reason": "invalid_password"},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            raise UnauthorizedException("Invalid username, email, or password.")

        if not user.is_active:
            self._audit_repo.record_event(
                db,
                event_type="auth.login_failed",
                actor_user_id=user.id,
                target_type="user",
                target_id=str(user.id),
                metadata_json={"reason": "user_inactive"},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            raise UnauthorizedException("User account is inactive.")

        now = _utc_now()
        if updated_hash is not None:
            self._user_repo.update_password_hash(db, user, updated_hash)
        self._user_repo.update_last_login(db, user, now)
        return user

    def create_session_tokens(
        self,
        db: Session,
        *,
        user: User,
        user_agent: str | None = None,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> IssuedTokens:
        """Create a new refresh session family and signed access JWT."""
        now = _utc_now()
        raw_refresh = generate_refresh_token()
        refresh_hash = hash_token(raw_refresh)
        expires_at = now + timedelta(days=self._settings.REFRESH_TOKEN_EXPIRE_DAYS)

        session_record = self._session_repo.create(
            db,
            user_id=user.id,
            refresh_token_hash=refresh_hash,
            family_id=uuid.uuid4(),
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        access_token = create_access_token(
            user.id,
            session_record.id,
            settings=self._settings,
        )
        self._audit_repo.record_event(
            db,
            event_type="auth.login_succeeded",
            actor_user_id=user.id,
            target_type="auth_session",
            target_id=str(session_record.id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        return IssuedTokens(
            access_token=access_token,
            refresh_token=raw_refresh,
            session=session_record,
            user=user,
        )

    def login(
        self,
        db: Session,
        *,
        identifier: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> IssuedTokens:
        """Authenticate a user and issue an access/refresh token pair."""
        user = self.authenticate_user(
            db,
            identifier=identifier,
            password=password,
            ip_address=ip_address,
            correlation_id=correlation_id,
        )
        return self.create_session_tokens(
            db,
            user=user,
            user_agent=user_agent,
            ip_address=ip_address,
            correlation_id=correlation_id,
        )

    def refresh_session(
        self,
        db: Session,
        *,
        raw_refresh_token: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> IssuedTokens:
        """Rotate a refresh token using PostgreSQL FOR UPDATE row locking."""
        now = _utc_now()
        token_hash = hash_token(raw_refresh_token)
        session_record = self._session_repo.get_by_token_hash_for_update(db, token_hash)

        if session_record is None:
            raise UnauthorizedException("Refresh token is invalid.")

        if session_record.rotated_at is not None or session_record.revoked_at is not None:
            revoked_count = self._session_repo.revoke_family(
                db, session_record.family_id, now
            )
            self._audit_repo.record_event(
                db,
                event_type="auth.refresh_reuse_detected",
                actor_user_id=session_record.user_id,
                target_type="auth_session",
                target_id=str(session_record.id),
                metadata_json={
                    "family_id": str(session_record.family_id),
                    "revoked_sessions": revoked_count,
                },
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            raise UnauthorizedException("Refresh session has been revoked.")

        user = self._user_repo.get_by_id(db, session_record.user_id)
        if (
            _as_utc(session_record.expires_at) <= now
            or user is None
            or not user.is_active
        ):
            self._session_repo.revoke_session(db, session_record, now)
            self._audit_repo.record_event(
                db,
                event_type="auth.refresh_rejected",
                actor_user_id=session_record.user_id,
                target_type="auth_session",
                target_id=str(session_record.id),
                metadata_json={"reason": "expired_or_inactive"},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            raise UnauthorizedException("Refresh session is expired or inactive.")

        self._session_repo.mark_rotated(db, session_record, now)

        new_raw_refresh = generate_refresh_token()
        new_session = self._session_repo.create(
            db,
            user_id=user.id,
            refresh_token_hash=hash_token(new_raw_refresh),
            family_id=session_record.family_id,
            expires_at=now + timedelta(days=self._settings.REFRESH_TOKEN_EXPIRE_DAYS),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        access_token = create_access_token(
            user.id,
            new_session.id,
            settings=self._settings,
        )
        self._audit_repo.record_event(
            db,
            event_type="auth.session_rotated",
            actor_user_id=user.id,
            target_type="auth_session",
            target_id=str(new_session.id),
            metadata_json={"family_id": str(session_record.family_id)},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

        return IssuedTokens(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            session=new_session,
            user=user,
        )

    def revoke_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> bool:
        """Revoke a single authentication session."""
        session_record = self._session_repo.get_by_id(db, session_id)
        if session_record is None:
            return False
        now = _utc_now()
        self._session_repo.revoke_session(db, session_record, now)
        self._audit_repo.record_event(
            db,
            event_type="auth.session_revoked",
            actor_user_id=actor_user_id or session_record.user_id,
            target_type="auth_session",
            target_id=str(session_record.id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        return True

    def revoke_all_sessions(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> int:
        """Revoke all active authentication sessions for a user (logout-all)."""
        now = _utc_now()
        revoked_count = self._session_repo.revoke_all_for_user(db, user_id, now)
        self._audit_repo.record_event(
            db,
            event_type="auth.logout_all",
            actor_user_id=actor_user_id or user_id,
            target_type="user",
            target_id=str(user_id),
            metadata_json={"revoked_sessions": revoked_count},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        return revoked_count

    def change_password(
        self,
        db: Session,
        *,
        user: User,
        current_password: str,
        new_password: str,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        """Verify current password, update Argon2id hash, and revoke active sessions."""
        is_valid, _ = verify_password(current_password, user.password_hash)
        if not is_valid:
            raise UnauthorizedException("Current password is incorrect.")

        if current_password == new_password:
            raise BadRequestException(
                "New password must be different from the current password."
            )

        now = _utc_now()
        new_hash = hash_password(new_password)
        self._user_repo.update_password_hash(
            db,
            user,
            new_hash,
            clear_must_change=True,
            changed_at=now,
        )
        revoked_count = self._session_repo.revoke_all_for_user(db, user.id, now)
        self._audit_repo.record_event(
            db,
            event_type="auth.password_changed",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            metadata_json={"revoked_sessions": revoked_count},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

    def request_password_reset(
        self,
        db: Session,
        *,
        email: str,
        reset_url_base: str = "http://localhost:5173/reset-password",
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        """Create a single-use hashed password-reset token and dispatch via EmailSender."""
        user = self._user_repo.get_by_email(db, email)
        if user is None or not user.is_active:
            return

        now = _utc_now()
        self._password_reset_repo.invalidate_active_for_user(db, user.id, now)

        raw_token = generate_reset_token()
        expires_at = now + timedelta(
            minutes=self._settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        )
        self._password_reset_repo.create(
            db,
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        self._audit_repo.record_event(
            db,
            event_type="auth.password_reset_requested",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

        separator = "&" if "?" in reset_url_base else "?"
        reset_url = f"{reset_url_base}{separator}token={raw_token}"
        self._email_sender.send_password_reset_email(
            to_email=user.email,
            reset_url=reset_url,
        )

    def confirm_password_reset(
        self,
        db: Session,
        *,
        raw_token: str,
        new_password: str,
        ip_address: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        """Validate single-use reset token, update password, and revoke all sessions."""
        now = _utc_now()
        token_hash = hash_token(raw_token)
        token_record = self._password_reset_repo.get_by_token_hash_for_update(
            db, token_hash
        )

        if (
            token_record is None
            or token_record.used_at is not None
            or _as_utc(token_record.expires_at) <= now
        ):
            raise BadRequestException("Password-reset token is invalid or expired.")

        user = self._user_repo.get_by_id(db, token_record.user_id)
        if user is None or not user.is_active:
            raise BadRequestException("Password-reset token is invalid or expired.")

        self._password_reset_repo.mark_used(db, token_record, now)
        self._user_repo.update_password_hash(
            db,
            user,
            hash_password(new_password),
            clear_must_change=True,
            changed_at=now,
        )
        revoked_count = self._session_repo.revoke_all_for_user(db, user.id, now)
        self._audit_repo.record_event(
            db,
            event_type="auth.password_reset_completed",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            metadata_json={"revoked_sessions": revoked_count},
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
