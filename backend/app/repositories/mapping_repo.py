"""Workspace-scoped repository for ColumnMapping and ImportFile mapping lookups."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.financial_enums import FinancialDocumentType
from app.models.imports import ColumnMapping, ImportFile


class MappingRepository:
    """Encapsulates workspace-isolated queries for ColumnMapping templates and file links."""

    def get_file_with_batch(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
    ) -> ImportFile | None:
        stmt = (
            select(ImportFile)
            .options(joinedload(ImportFile.import_batch))
            .where(
                ImportFile.id == file_id,
                ImportFile.workspace_id == workspace_id,
            )
        )
        return db.scalar(stmt)

    def get_mapping_for_workspace(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        mapping_id: uuid.UUID,
    ) -> ColumnMapping | None:
        stmt = select(ColumnMapping).where(
            ColumnMapping.id == mapping_id,
            ColumnMapping.workspace_id == workspace_id,
        )
        return db.scalar(stmt)

    def get_template_by_name(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        name: str,
    ) -> ColumnMapping | None:
        stmt = select(ColumnMapping).where(
            ColumnMapping.workspace_id == workspace_id,
            ColumnMapping.document_type == document_type,
            ColumnMapping.is_template.is_(True),
            func.lower(ColumnMapping.name) == name.strip().lower(),
        )
        return db.scalar(stmt)

    def list_templates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ColumnMapping], int]:
        filters: list[Any] = [
            ColumnMapping.workspace_id == workspace_id,
            ColumnMapping.is_template.is_(True),
        ]
        if document_type is not None:
            filters.append(ColumnMapping.document_type == document_type)

        total = int(db.scalar(select(func.count(ColumnMapping.id)).where(*filters)) or 0)
        stmt = (
            select(ColumnMapping)
            .where(*filters)
            .order_by(ColumnMapping.is_default.desc(), ColumnMapping.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).all()), total

    def clear_default_templates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        exclude_id: uuid.UUID | None = None,
    ) -> None:
        stmt = select(ColumnMapping).where(
            ColumnMapping.workspace_id == workspace_id,
            ColumnMapping.document_type == document_type,
            ColumnMapping.is_template.is_(True),
            ColumnMapping.is_default.is_(True),
        )
        for existing in db.scalars(stmt).all():
            if exclude_id is None or existing.id != exclude_id:
                existing.is_default = False

    def create_mapping(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        created_by_user_id: uuid.UUID,
        document_type: FinancialDocumentType,
        name: str | None,
        mapping_json: dict[str, Any],
        is_template: bool,
        is_default: bool,
    ) -> ColumnMapping:
        mapping = ColumnMapping(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            document_type=document_type,
            name=name,
            mapping_json=mapping_json,
            is_template=is_template,
            is_default=is_default,
        )
        db.add(mapping)
        return mapping

    def count_files_referencing_mapping(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        mapping_id: uuid.UUID,
    ) -> int:
        return int(
            db.scalar(
                select(func.count(ImportFile.id)).where(
                    ImportFile.workspace_id == workspace_id,
                    ImportFile.column_mapping_id == mapping_id,
                )
            )
            or 0
        )

    def delete_mapping(self, db: Session, mapping: ColumnMapping) -> None:
        db.delete(mapping)
