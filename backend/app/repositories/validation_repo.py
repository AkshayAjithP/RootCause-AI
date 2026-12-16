"""Workspace-scoped repository for ImportRecord and ValidationIssue persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.financial_enums import (
    ImportBatchStatus,
    ImportRecordStatus,
    ValidationSeverity,
)
from app.models.imports import ImportBatch, ImportRecord, ValidationIssue


class ValidationRepository:
    """Encapsulates workspace-isolated persistence and queries for validation."""

    def claim_batch_for_validation(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        started_at: datetime,
    ) -> bool:
        """Atomically transition an eligible batch to VALIDATING (returns False if already claimed)."""
        stmt = (
            update(ImportBatch)
            .where(
                ImportBatch.id == batch_id,
                ImportBatch.workspace_id == workspace_id,
                ImportBatch.status.in_(
                    (
                        ImportBatchStatus.PENDING,
                        ImportBatchStatus.FAILED,
                        ImportBatchStatus.VALIDATED,
                    )
                ),
                ~exists().where(
                    ImportRecord.workspace_id == workspace_id,
                    ImportRecord.import_batch_id == batch_id,
                    ImportRecord.status == ImportRecordStatus.PERSISTED,
                ),
            )
            .values(
                status=ImportBatchStatus.VALIDATING,
                started_at=started_at,
                completed_at=None,
                error_summary=None,
                total_rows=0,
                valid_rows=0,
                invalid_rows=0,
                skipped_rows=0,
                conflict_rows=0,
            )
            .returning(ImportBatch.id)
        )
        return db.scalar(stmt) is not None

    def has_persisted_records(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> bool:
        count = db.scalar(
            select(func.count(ImportRecord.id)).where(
                ImportRecord.workspace_id == workspace_id,
                ImportRecord.import_batch_id == batch_id,
                ImportRecord.status == ImportRecordStatus.PERSISTED,
            )
        )
        return bool(count and count > 0)

    def clear_unpersisted_batch_validation(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> None:
        """Safely remove prior unpersisted validation results (respecting RESTRICT FK)."""
        # 1. Delete ValidationIssue rows first (validation_issues.import_record_id is ON DELETE RESTRICT)
        unpersisted_record_ids = select(ImportRecord.id).where(
            ImportRecord.workspace_id == workspace_id,
            ImportRecord.import_batch_id == batch_id,
            ImportRecord.status != ImportRecordStatus.PERSISTED,
        )
        db.execute(
            delete(ValidationIssue).where(
                ValidationIssue.workspace_id == workspace_id,
                ValidationIssue.import_batch_id == batch_id,
                (ValidationIssue.import_record_id.is_(None))
                | (ValidationIssue.import_record_id.in_(unpersisted_record_ids)),
            )
        )
        # 2. Delete only non-persisted ImportRecord rows
        db.execute(
            delete(ImportRecord).where(
                ImportRecord.workspace_id == workspace_id,
                ImportRecord.import_batch_id == batch_id,
                ImportRecord.status != ImportRecordStatus.PERSISTED,
            )
        )

    def list_records_paginated(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        status: ImportRecordStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ImportRecord], int]:
        filters: list[Any] = [
            ImportRecord.workspace_id == workspace_id,
            ImportRecord.import_batch_id == batch_id,
        ]
        if status is not None:
            filters.append(ImportRecord.status == status)

        total = int(db.scalar(select(func.count(ImportRecord.id)).where(*filters)) or 0)
        stmt = (
            select(ImportRecord)
            .options(selectinload(ImportRecord.validation_issues))
            .where(*filters)
            .order_by(ImportRecord.import_file_id.asc(), ImportRecord.row_number.asc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).unique().all()), total

    def list_issues_paginated(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        severity: ValidationSeverity | None = None,
        issue_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ValidationIssue], int]:
        filters: list[Any] = [
            ValidationIssue.workspace_id == workspace_id,
            ValidationIssue.import_batch_id == batch_id,
        ]
        if severity is not None:
            filters.append(ValidationIssue.severity == severity)
        if issue_code and issue_code.strip():
            filters.append(ValidationIssue.issue_code == issue_code.strip())

        total = int(db.scalar(select(func.count(ValidationIssue.id)).where(*filters)) or 0)
        stmt = (
            select(ValidationIssue)
            .where(*filters)
            .order_by(ValidationIssue.created_at.asc(), ValidationIssue.id.asc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).all()), total
