"""Data-access repository for AuthSession entities."""

from datetime import datetime
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.auth_session import AuthSession


class SessionRepository:
    """Encapsulates persistence queries and row-locking for refresh sessions."""

    def create(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        refresh_token_hash: str,
        family_id: uuid.UUID,
        expires_at: datetime,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthSession:
        session_record = AuthSession(
            user_id=user_id,
            refresh_token_hash=refresh_token_hash,
            family_id=family_id,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        db.add(session_record)
        db.flush()
        return session_record

    def get_by_id(self, db: Session, session_id: uuid.UUID) -> AuthSession | None:
        return db.get(AuthSession, session_id)

    def get_by_token_hash(
        self, db: Session, refresh_token_hash: str
    ) -> AuthSession | None:
        stmt = select(AuthSession).where(
            AuthSession.refresh_token_hash == refresh_token_hash
        )
        return db.scalar(stmt)

    def get_by_token_hash_for_update(
        self, db: Session, refresh_token_hash: str
    ) -> AuthSession | None:
        """Fetch an AuthSession with a PostgreSQL FOR UPDATE row lock."""
        stmt = (
            select(AuthSession)
            .where(AuthSession.refresh_token_hash == refresh_token_hash)
            .with_for_update()
        )
        return db.scalar(stmt)

    def mark_rotated(
        self,
        db: Session,
        session_record: AuthSession,
        rotated_at: datetime,
    ) -> AuthSession:
        session_record.rotated_at = rotated_at
        session_record.revoked_at = rotated_at
        session_record.last_used_at = rotated_at
        db.add(session_record)
        return session_record

    def revoke_session(
        self,
        db: Session,
        session_record: AuthSession,
        revoked_at: datetime,
    ) -> AuthSession:
        if session_record.revoked_at is None:
            session_record.revoked_at = revoked_at
            db.add(session_record)
        return session_record

    def revoke_family(
        self,
        db: Session,
        family_id: uuid.UUID,
        revoked_at: datetime,
    ) -> int:
        stmt = (
            update(AuthSession)
            .where(
                AuthSession.family_id == family_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        result = db.execute(stmt)
        return int(result.rowcount or 0)

    def revoke_all_for_user(
        self,
        db: Session,
        user_id: uuid.UUID,
        revoked_at: datetime,
    ) -> int:
        stmt = (
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        result = db.execute(stmt)
        return int(result.rowcount or 0)
