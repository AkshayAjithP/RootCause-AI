"""Data-access repository for User entities."""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """Encapsulates persistence queries for User accounts."""

    def get_by_id(self, db: Session, user_id: uuid.UUID) -> User | None:
        return db.get(User, user_id)

    def get_by_username(self, db: Session, username: str) -> User | None:
        normalized = username.strip().lower()
        stmt = select(User).where(func.lower(User.username) == normalized)
        return db.scalar(stmt)

    def get_by_email(self, db: Session, email: str) -> User | None:
        normalized = email.strip().lower()
        stmt = select(User).where(func.lower(User.email) == normalized)
        return db.scalar(stmt)

    def get_by_login_identifier(self, db: Session, identifier: str) -> User | None:
        """Look up a user case-insensitively by username or email."""
        normalized = identifier.strip().lower()
        if not normalized:
            return None
        stmt = select(User).where(
            or_(
                func.lower(User.username) == normalized,
                func.lower(User.email) == normalized,
            )
        )
        return db.scalar(stmt)

    def update_password_hash(
        self,
        db: Session,
        user: User,
        password_hash: str,
        *,
        clear_must_change: bool = False,
        changed_at: datetime | None = None,
    ) -> User:
        user.password_hash = password_hash
        if clear_must_change:
            user.must_change_password = False
        if changed_at is not None:
            user.password_changed_at = changed_at
        db.add(user)
        return user

    def update_last_login(
        self, db: Session, user: User, logged_in_at: datetime
    ) -> User:
        user.last_login_at = logged_in_at
        db.add(user)
        return user

    def create(
        self,
        db: Session,
        *,
        username: str,
        email: str,
        full_name: str,
        password_hash: str,
        is_super_admin: bool = False,
        must_change_password: bool = True,
    ) -> User:
        user = User(
            username=username.strip().lower(),
            email=email.strip().lower(),
            full_name=full_name.strip(),
            password_hash=password_hash,
            is_active=True,
            is_super_admin=is_super_admin,
            must_change_password=must_change_password,
        )
        db.add(user)
        db.flush()
        return user

    def list_paginated(
        self,
        db: Session,
        *,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        filters = []
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(User.username).like(term),
                    func.lower(User.email).like(term),
                    func.lower(User.full_name).like(term),
                )
            )

        total = int(db.scalar(select(func.count(User.id)).where(*filters)) or 0)
        stmt = (
            select(User)
            .where(*filters)
            .order_by(User.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).all()), total

    def set_active_status(
        self, db: Session, user: User, *, is_active: bool
    ) -> User:
        user.is_active = is_active
        db.add(user)
        return user
