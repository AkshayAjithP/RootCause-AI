"""Data-access repository for immutable SecurityAuditLog records."""

from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import SecurityAuditLog


class AuditRepository:
    """Encapsulates append-only persistence for security audit events."""

    def record_event(
        self,
        db: Session,
        *,
        event_type: str,
        actor_user_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> SecurityAuditLog:
        entry = SecurityAuditLog(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            metadata_json=metadata_json,
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.add(entry)
        return entry

    def _list_paginated(
        self,
        db: Session,
        *,
        base_filters: list[Any],
        event_type: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SecurityAuditLog], int]:
        filters = list(base_filters)
        if event_type and event_type.strip():
            filters.append(SecurityAuditLog.event_type == event_type.strip())
        if actor_user_id is not None:
            filters.append(SecurityAuditLog.actor_user_id == actor_user_id)

        total = int(
            db.scalar(select(func.count(SecurityAuditLog.id)).where(*filters)) or 0
        )
        stmt = (
            select(SecurityAuditLog)
            .where(*filters)
            .order_by(SecurityAuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).all()), total

    def list_platform_paginated(
        self,
        db: Session,
        *,
        event_type: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SecurityAuditLog], int]:
        """Return paginated platform-level audit logs (strictly workspace_id IS NULL)."""
        return self._list_paginated(
            db,
            base_filters=[SecurityAuditLog.workspace_id.is_(None)],
            event_type=event_type,
            actor_user_id=actor_user_id,
            limit=limit,
            offset=offset,
        )

    def list_workspace_paginated(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        event_type: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[SecurityAuditLog], int]:
        """Return paginated workspace-scoped audit logs for one validated workspace."""
        return self._list_paginated(
            db,
            base_filters=[SecurityAuditLog.workspace_id == workspace_id],
            event_type=event_type,
            actor_user_id=actor_user_id,
            limit=limit,
            offset=offset,
        )
