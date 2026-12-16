"""Data-access repository for workspace-scoped ImportBatch and ImportFile records."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.financial_enums import (
    FinancialDocumentType,
    ImportBatchStatus,
    StorageProvider,
)
from app.models.imports import ImportBatch, ImportFile


class ImportRepository:
    """Encapsulates workspace-scoped persistence and queries for imports."""

    def create_batch(
        self,
        db: Session,
        *,
        batch_id: uuid.UUID,
        workspace_id: uuid.UUID,
        uploaded_by_user_id: uuid.UUID,
        document_type: FinancialDocumentType,
        correlation_id: str | None,
        status: ImportBatchStatus = ImportBatchStatus.PENDING,
    ) -> ImportBatch:
        batch = ImportBatch(
            id=batch_id,
            workspace_id=workspace_id,
            uploaded_by_user_id=uploaded_by_user_id,
            document_type=document_type,
            status=status,
            correlation_id=correlation_id,
        )
        db.add(batch)
        return batch

    def create_file(
        self,
        db: Session,
        *,
        file_id: uuid.UUID,
        workspace_id: uuid.UUID,
        import_batch_id: uuid.UUID,
        original_filename: str,
        content_type: str,
        file_size_bytes: int,
        file_hash: str,
        storage_provider: StorageProvider,
        storage_key: str,
    ) -> ImportFile:
        record = ImportFile(
            id=file_id,
            workspace_id=workspace_id,
            import_batch_id=import_batch_id,
            original_filename=original_filename,
            content_type=content_type,
            file_size_bytes=file_size_bytes,
            file_hash=file_hash,
            storage_provider=storage_provider,
            storage_key=storage_key,
        )
        db.add(record)
        return record

    def find_latest_files_by_hashes(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_hashes: set[str],
    ) -> dict[str, ImportFile]:
        """Return the most recent existing ImportFile in the workspace per SHA-256 hash."""
        if not file_hashes:
            return {}
        stmt = (
            select(ImportFile)
            .where(
                ImportFile.workspace_id == workspace_id,
                ImportFile.file_hash.in_(file_hashes),
            )
            .order_by(ImportFile.created_at.desc(), ImportFile.id.desc())
        )
        latest: dict[str, ImportFile] = {}
        for item in db.scalars(stmt).all():
            if item.file_hash not in latest:
                latest[item.file_hash] = item
        return latest

    def find_prior_file_for_hash(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_hash: str,
        before_created_at: datetime,
        exclude_file_id: uuid.UUID,
    ) -> ImportFile | None:
        """Find the most recent file with the same hash uploaded strictly prior to this file."""
        stmt = (
            select(ImportFile)
            .where(
                ImportFile.workspace_id == workspace_id,
                ImportFile.file_hash == file_hash,
                ImportFile.id != exclude_file_id,
                ImportFile.created_at <= before_created_at,
            )
            .order_by(ImportFile.created_at.desc(), ImportFile.id.desc())
            .limit(1)
        )
        return db.scalar(stmt)

    def get_batch_for_workspace(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
    ) -> ImportBatch | None:
        stmt = (
            select(ImportBatch)
            .options(
                joinedload(ImportBatch.uploaded_by_user),
                selectinload(ImportBatch.files),
            )
            .where(
                ImportBatch.id == batch_id,
                ImportBatch.workspace_id == workspace_id,
            )
        )
        return db.scalar(stmt)

    def list_batches_paginated(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType | None = None,
        status: ImportBatchStatus | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ImportBatch], int]:
        filters: list[Any] = [ImportBatch.workspace_id == workspace_id]
        if document_type is not None:
            filters.append(ImportBatch.document_type == document_type)
        if status is not None:
            filters.append(ImportBatch.status == status)
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                exists().where(
                    ImportFile.import_batch_id == ImportBatch.id,
                    ImportFile.workspace_id == workspace_id,
                    ImportFile.original_filename.ilike(term),
                )
            )

        total = int(
            db.scalar(select(func.count(ImportBatch.id)).where(*filters)) or 0
        )
        stmt = (
            select(ImportBatch)
            .options(
                joinedload(ImportBatch.uploaded_by_user),
                selectinload(ImportBatch.files),
            )
            .where(*filters)
            .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(db.scalars(stmt).unique().all()), total

    def get_duplicate_batch_ids(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batches: list[ImportBatch],
    ) -> set[uuid.UUID]:
        """Return batch IDs whose files match an earlier upload hash in the workspace."""
        all_hashes = {
            f.file_hash for batch in batches for f in batch.files
        }
        if not all_hashes:
            return set()

        stmt = (
            select(ImportFile.file_hash, ImportFile.created_at, ImportFile.id)
            .where(
                ImportFile.workspace_id == workspace_id,
                ImportFile.file_hash.in_(all_hashes),
            )
            .order_by(ImportFile.created_at.asc(), ImportFile.id.asc())
        )
        earliest_by_hash: dict[str, tuple[datetime, uuid.UUID]] = {}
        for fhash, created_at, fid in db.execute(stmt).all():
            if fhash not in earliest_by_hash:
                earliest_by_hash[fhash] = (created_at, fid)

        duplicate_batches: set[uuid.UUID] = set()
        for batch in batches:
            for f in batch.files:
                earliest = earliest_by_hash.get(f.file_hash)
                if earliest is not None and earliest[1] != f.id:
                    duplicate_batches.add(batch.id)
                    break
        return duplicate_batches
