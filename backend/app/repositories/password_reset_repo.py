"""Data-access repository for PasswordResetToken entities."""

from datetime import datetime
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.password_reset import PasswordResetToken


class PasswordResetRepository:
    """Encapsulates persistence queries for single-use password-reset tokens."""

    def create(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> PasswordResetToken:
        record = PasswordResetToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        db.add(record)
        db.flush()
        return record

    def get_by_token_hash_for_update(
        self, db: Session, token_hash: str
    ) -> PasswordResetToken | None:
        stmt = (
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == token_hash)
            .with_for_update()
        )
        return db.scalar(stmt)

    def mark_used(
        self,
        db: Session,
        record: PasswordResetToken,
        used_at: datetime,
    ) -> PasswordResetToken:
        record.used_at = used_at
        db.add(record)
        return record

    def invalidate_active_for_user(
        self,
        db: Session,
        user_id: uuid.UUID,
        invalidated_at: datetime,
    ) -> int:
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=invalidated_at)
        )
        result = db.execute(stmt)
        return int(result.rowcount or 0)
