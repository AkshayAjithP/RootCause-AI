"""Data-access repository for Workspace entities."""

from datetime import datetime
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.membership import WorkspaceMembership
from app.models.workspace import Workspace


class WorkspaceRepository:
    """Encapsulates persistence queries for Workspace records."""

    def get_by_id(self, db: Session, workspace_id: uuid.UUID) -> Workspace | None:
        return db.get(Workspace, workspace_id)

    def get_by_id_for_update(
        self, db: Session, workspace_id: uuid.UUID
    ) -> Workspace | None:
        stmt = (
            select(Workspace)
            .where(Workspace.id == workspace_id)
            .with_for_update()
        )
        return db.scalar(stmt)

    def get_by_slug(self, db: Session, slug: str) -> Workspace | None:
        normalized = slug.strip().lower()
        stmt = select(Workspace).where(func.lower(Workspace.slug) == normalized)
        return db.scalar(stmt)

    def list_for_user(
        self, db: Session, user_id: uuid.UUID
    ) -> list[tuple[Workspace, WorkspaceMembership]]:
        stmt = (
            select(Workspace, WorkspaceMembership)
            .join(
                WorkspaceMembership,
                WorkspaceMembership.workspace_id == Workspace.id,
            )
            .where(
                WorkspaceMembership.user_id == user_id,
                WorkspaceMembership.is_active.is_(True),
                Workspace.is_active.is_(True),
            )
            .order_by(Workspace.name.asc())
        )
        return list(db.execute(stmt).all())

    def list_all_paginated(
        self,
        db: Session,
        *,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[Workspace, int]], int]:
        """Return paginated workspace metadata paired with active member counts."""
        base_filter = []
        if is_active is not None:
            base_filter.append(Workspace.is_active.is_(is_active))

        total_stmt = select(func.count(Workspace.id)).where(*base_filter)
        total = int(db.scalar(total_stmt) or 0)

        member_count_subq = (
            select(
                WorkspaceMembership.workspace_id.label("ws_id"),
                func.count(WorkspaceMembership.id).label("member_count"),
            )
            .where(WorkspaceMembership.is_active.is_(True))
            .group_by(WorkspaceMembership.workspace_id)
            .subquery()
        )

        stmt = (
            select(
                Workspace,
                func.coalesce(member_count_subq.c.member_count, 0),
            )
            .outerjoin(
                member_count_subq,
                member_count_subq.c.ws_id == Workspace.id,
            )
            .where(*base_filter)
            .order_by(Workspace.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = [(row[0], int(row[1])) for row in db.execute(stmt).all()]
        return rows, total

    def create(
        self,
        db: Session,
        *,
        name: str,
        slug: str,
        created_by_user_id: uuid.UUID,
    ) -> Workspace:
        workspace = Workspace(
            name=name,
            slug=slug,
            created_by_user_id=created_by_user_id,
        )
        db.add(workspace)
        db.flush()
        return workspace

    def update_name(self, db: Session, workspace: Workspace, name: str) -> Workspace:
        workspace.name = name
        db.add(workspace)
        return workspace

    def set_active_status(
        self,
        db: Session,
        workspace: Workspace,
        *,
        is_active: bool,
        changed_at: datetime,
    ) -> Workspace:
        workspace.is_active = is_active
        workspace.deactivated_at = None if is_active else changed_at
        db.add(workspace)
        return workspace
