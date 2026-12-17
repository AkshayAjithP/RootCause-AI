"""Workspace-scoped repository for Vendors, VendorAliases, and VendorResolutionCases."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.financial_enums import VendorResolutionStatus
from app.models.imports import (
    ImportRecord,
    Vendor,
    VendorAlias,
    VendorResolutionCase,
    VendorResolutionCaseRecord,
)


class VendorRepository:
    """Encapsulates workspace-isolated persistence for vendor identity resolution."""

    def get_vendor_by_id(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_id: uuid.UUID,
    ) -> Vendor | None:
        return db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.id == vendor_id,
            )
        )

    def get_vendor_by_code(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_code: str,
    ) -> Vendor | None:
        return db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.vendor_code == vendor_code,
            )
        )

    def get_vendor_by_normalized_name(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        normalized_name: str,
    ) -> Vendor | None:
        return db.scalar(
            select(Vendor).where(
                Vendor.workspace_id == workspace_id,
                Vendor.normalized_name == normalized_name,
            )
        )

    def get_alias_by_normalized(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        normalized_alias: str,
    ) -> VendorAlias | None:
        return db.scalar(
            select(VendorAlias).where(
                VendorAlias.workspace_id == workspace_id,
                VendorAlias.normalized_alias == normalized_alias,
            )
        )

    def list_aliases_for_vendor(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_id: uuid.UUID,
    ) -> list[VendorAlias]:
        return list(
            db.scalars(
                select(VendorAlias).where(
                    VendorAlias.workspace_id == workspace_id,
                    VendorAlias.vendor_id == vendor_id,
                )
            ).all()
        )

    def find_pending_case(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        vendor_code_raw: str | None,
        vendor_name_raw: str | None,
    ) -> VendorResolutionCase | None:
        stmt = select(VendorResolutionCase).where(
            VendorResolutionCase.workspace_id == workspace_id,
            VendorResolutionCase.import_batch_id == batch_id,
            VendorResolutionCase.status == VendorResolutionStatus.PENDING,
        )
        if vendor_code_raw is None:
            stmt = stmt.where(VendorResolutionCase.vendor_code_raw.is_(None))
        else:
            stmt = stmt.where(VendorResolutionCase.vendor_code_raw == vendor_code_raw)
        if vendor_name_raw is None:
            stmt = stmt.where(VendorResolutionCase.vendor_name_raw.is_(None))
        else:
            stmt = stmt.where(VendorResolutionCase.vendor_name_raw == vendor_name_raw)
        return db.scalar(stmt)

    def link_record_to_case_if_absent(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        case_id: uuid.UUID,
        record: ImportRecord,
    ) -> None:
        existing = db.scalar(
            select(VendorResolutionCaseRecord).where(
                VendorResolutionCaseRecord.workspace_id == workspace_id,
                VendorResolutionCaseRecord.import_record_id == record.id,
            )
        )
        if existing is None:
            db.add(
                VendorResolutionCaseRecord(
                    workspace_id=workspace_id,
                    resolution_case_id=case_id,
                    import_record_id=record.id,
                )
            )
