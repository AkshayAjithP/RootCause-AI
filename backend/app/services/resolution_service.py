"""Atomic resolution service for VendorResolutionCases and DocumentChangeSets (WP-06.4)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.models.financial import (
    FinancialDocumentRevision,
    GoodsReceipt,
    GoodsReceiptLine,
    Invoice,
    InvoiceLine,
    Payment,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.models.financial_enums import (
    ChangeSetStatus,
    DocumentChangeType,
    DocumentLinkMethod,
    FinancialDirection,
    FinancialDocumentType,
    ImportRecordStatus,
    InvoiceSubtype,
    VendorResolutionStatus,
)
from app.models.imports import (
    ImportBatch,
    ImportRecord,
    Vendor,
    VendorAlias,
    VendorResolutionCase,
    VendorResolutionCaseRecord,
)
from app.models.transaction_linking import (
    DocumentChangeSet,
    DocumentChangeSetRecord,
    InvoiceGoodsReceiptLink,
)
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.transaction_commit_repo import TransactionCommitRepository
from app.schemas.transactions import (
    DocumentChangeSetDetailResponse,
    DocumentChangeSetSummaryResponse,
    HeldImportRecordSummary,
    PaginatedDocumentChangeSetsResponse,
    PaginatedVendorResolutionCasesResponse,
    ResolveChangeSetRequest,
    ResolveVendorCaseRequest,
    VendorResolutionCaseDetailResponse,
    VendorResolutionCaseSummaryResponse,
    VendorSummaryResponse,
)
from app.services.document_linking_service import DocumentLinkingService
from app.services.transaction_commit_service import (
    TransactionCommitService,
    _group_key_for_record,
    _norm_str,
    _to_date,
    _to_decimal,
)
from app.services.vendor_resolution_service import (
    normalize_vendor_code,
    normalize_vendor_name,
)


def _serialize_vendor_case(c: VendorResolutionCase) -> VendorResolutionCaseSummaryResponse:
    cands = c.candidate_vendor_ids_json if isinstance(c.candidate_vendor_ids_json, list) else []
    return VendorResolutionCaseSummaryResponse(
        id=c.id,
        workspace_id=c.workspace_id,
        import_batch_id=c.import_batch_id,
        vendor_code_raw=c.vendor_code_raw,
        vendor_name_raw=c.vendor_name_raw,
        ambiguity_reason=c.ambiguity_reason,
        candidate_vendor_ids=[str(x) for x in cands],
        status=c.status,
        resolved_vendor_id=c.resolved_vendor_id,
        save_alias=c.save_alias,
        resolved_by_user_id=c.resolved_by_user_id,
        resolved_at=c.resolved_at,
        resolution_reason=c.resolution_reason,
        created_at=c.created_at,
    )


def _serialize_change_set(cs: DocumentChangeSet) -> DocumentChangeSetSummaryResponse:
    return DocumentChangeSetSummaryResponse(
        id=cs.id,
        workspace_id=cs.workspace_id,
        import_batch_id=cs.import_batch_id,
        document_type=cs.document_type,
        purchase_order_id=cs.purchase_order_id,
        goods_receipt_id=cs.goods_receipt_id,
        invoice_id=cs.invoice_id,
        payment_id=cs.payment_id,
        base_revision_number=cs.base_revision_number,
        status=cs.status,
        diff_summary_json=cs.diff_summary_json,
        resolved_by_user_id=cs.resolved_by_user_id,
        resolved_at=cs.resolved_at,
        resolution_reason=cs.resolution_reason,
        created_at=cs.created_at,
    )


class ResolutionService:
    """Handles explicit resolution of vendor cases and document-level change sets."""

    def __init__(
        self,
        *,
        commit_repo: TransactionCommitRepository | None = None,
        commit_service: TransactionCommitService | None = None,
        linking_service: DocumentLinkingService | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self.commit_repo = commit_repo or TransactionCommitRepository()
        self.commit_service = commit_service or TransactionCommitService()
        self.linking_service = linking_service or DocumentLinkingService()
        self.audit_repo = audit_repo or AuditRepository()

    # ------------------------------------------------------------------
    # Vendor Resolution Cases
    # ------------------------------------------------------------------

    def list_vendor_cases(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID | None = None,
        status: VendorResolutionStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedVendorResolutionCasesResponse:
        base = select(VendorResolutionCase).where(
            VendorResolutionCase.workspace_id == workspace_id
        )
        if batch_id is not None:
            base = base.where(VendorResolutionCase.import_batch_id == batch_id)
        if status is not None:
            base = base.where(VendorResolutionCase.status == status)
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            db.scalars(
                base.order_by(VendorResolutionCase.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedVendorResolutionCasesResponse(
            items=[_serialize_vendor_case(c) for c in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_vendor_case_detail(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        case_id: uuid.UUID,
    ) -> VendorResolutionCaseDetailResponse:
        vcase = db.scalar(
            select(VendorResolutionCase).where(
                VendorResolutionCase.workspace_id == workspace_id,
                VendorResolutionCase.id == case_id,
            )
        )
        if vcase is None:
            raise NotFoundException(
                "Vendor resolution case not found.",
                code="VENDOR_RESOLUTION_CASE_NOT_FOUND",
            )

        cand_uuids: list[uuid.UUID] = []
        if isinstance(vcase.candidate_vendor_ids_json, list):
            for raw in vcase.candidate_vendor_ids_json:
                try:
                    cand_uuids.append(uuid.UUID(str(raw)))
                except ValueError:
                    continue

        candidate_vendors: list[VendorSummaryResponse] = []
        if cand_uuids:
            vendors = db.scalars(
                select(Vendor).where(
                    Vendor.workspace_id == workspace_id,
                    Vendor.id.in_(cand_uuids),
                )
            ).all()
            candidate_vendors = [
                VendorSummaryResponse(
                    id=v.id,
                    workspace_id=v.workspace_id,
                    vendor_code=v.vendor_code,
                    canonical_name=v.canonical_name,
                    normalized_name=v.normalized_name,
                    tax_id=v.tax_id,
                    is_active=v.is_active,
                    created_at=v.created_at,
                )
                for v in vendors
            ]

        held_records = list(
            db.scalars(
                select(ImportRecord)
                .join(
                    VendorResolutionCaseRecord,
                    (VendorResolutionCaseRecord.workspace_id == ImportRecord.workspace_id)
                    & (VendorResolutionCaseRecord.import_record_id == ImportRecord.id),
                )
                .where(
                    VendorResolutionCaseRecord.workspace_id == workspace_id,
                    VendorResolutionCaseRecord.resolution_case_id == vcase.id,
                )
                .order_by(ImportRecord.row_number.asc())
            ).all()
        )
        return VendorResolutionCaseDetailResponse(
            **_serialize_vendor_case(vcase).model_dump(),
            candidate_vendors=candidate_vendors,
            held_records=[
                HeldImportRecordSummary(
                    id=r.id,
                    import_file_id=r.import_file_id,
                    row_number=r.row_number,
                    status=r.status,
                    normalized_payload=r.normalized_payload,
                )
                for r in held_records
            ],
        )

    def resolve_vendor_case(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        case_id: uuid.UUID,
        req: ResolveVendorCaseRequest,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> VendorResolutionCaseSummaryResponse:
        vcase = db.scalar(
            select(VendorResolutionCase)
            .where(
                VendorResolutionCase.workspace_id == workspace_id,
                VendorResolutionCase.id == case_id,
            )
            .with_for_update()
        )
        if vcase is None:
            raise NotFoundException(
                "Vendor resolution case not found.",
                code="VENDOR_RESOLUTION_CASE_NOT_FOUND",
            )
        if vcase.status != VendorResolutionStatus.PENDING:
            raise ConflictException(
                "Vendor resolution case is already resolved.",
                code="VENDOR_CASE_ALREADY_RESOLVED",
            )

        held_records = list(
            db.scalars(
                select(ImportRecord)
                .join(
                    VendorResolutionCaseRecord,
                    (VendorResolutionCaseRecord.workspace_id == ImportRecord.workspace_id)
                    & (VendorResolutionCaseRecord.import_record_id == ImportRecord.id),
                )
                .where(
                    VendorResolutionCaseRecord.workspace_id == workspace_id,
                    VendorResolutionCaseRecord.resolution_case_id == vcase.id,
                )
                .order_by(ImportRecord.import_file_id.asc(), ImportRecord.row_number.asc())
                .with_for_update()
            ).all()
        )
        batch = db.scalar(
            select(ImportBatch)
            .where(
                ImportBatch.workspace_id == workspace_id,
                ImportBatch.id == vcase.import_batch_id,
            )
            .with_for_update()
        )
        if batch is None:
            raise NotFoundException("Import batch not found.", code="IMPORT_BATCH_NOT_FOUND")

        now = datetime.now(UTC)

        if req.action == "reject":
            vcase.status = VendorResolutionStatus.REJECTED
            vcase.resolved_by_user_id = actor.id
            vcase.resolved_at = now
            vcase.resolution_reason = req.reason.strip()
            for rec in held_records:
                rec.status = ImportRecordStatus.DUPLICATE_SKIPPED
                rec.conflict_reason = f"Vendor resolution rejected: {req.reason.strip()}"
            self._sync_batch_counts(db, batch=batch)
            self.audit_repo.record_event(
                db,
                event_type="vendor.resolution_rejected",
                actor_user_id=actor.id,
                workspace_id=workspace_id,
                target_type="vendor_resolution_case",
                target_id=str(vcase.id),
                metadata_json={"reason": req.reason.strip()},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            return _serialize_vendor_case(vcase)

        target_vendor: Vendor | None = None
        if req.action == "select_existing":
            if req.vendor_id is None:
                raise BadRequestException(
                    "vendor_id is required when action is 'select_existing'.",
                    code="VENDOR_ID_REQUIRED",
                )
            target_vendor = db.scalar(
                select(Vendor).where(
                    Vendor.workspace_id == workspace_id,
                    Vendor.id == req.vendor_id,
                )
            )
            if target_vendor is None:
                raise NotFoundException(
                    "Selected vendor not found in this workspace.",
                    code="VENDOR_NOT_FOUND",
                )
            if req.save_alias and vcase.vendor_name_raw:
                norm_alias = normalize_vendor_name(vcase.vendor_name_raw)
                if norm_alias:
                    existing_alias = db.scalar(
                        select(VendorAlias).where(
                            VendorAlias.workspace_id == workspace_id,
                            VendorAlias.normalized_alias == norm_alias,
                        )
                    )
                    if existing_alias is None:
                        db.add(
                            VendorAlias(
                                workspace_id=workspace_id,
                                vendor_id=target_vendor.id,
                                alias_name=vcase.vendor_name_raw.strip(),
                                normalized_alias=norm_alias,
                                created_by_user_id=actor.id,
                            )
                        )
                    elif existing_alias.vendor_id != target_vendor.id:
                        raise ConflictException(
                            "Vendor alias already belongs to another vendor in this workspace.",
                            code="VENDOR_ALIAS_CONFLICT",
                        )
        else:  # create_new
            canon = (req.canonical_name or vcase.vendor_name_raw or "").strip()
            norm = normalize_vendor_name(canon)
            if not canon or not norm:
                raise BadRequestException(
                    "A valid canonical_name is required to create a new vendor.",
                    code="VENDOR_NAME_REQUIRED",
                )
            vcode = normalize_vendor_code(
                req.vendor_code if req.vendor_code is not None else vcase.vendor_code_raw
            )
            target_vendor = Vendor(
                workspace_id=workspace_id,
                vendor_code=vcode,
                canonical_name=canon[:255],
                normalized_name=norm[:255],
                is_active=True,
            )
            try:
                db.add(target_vendor)
                db.flush()
            except IntegrityError as exc:
                db.rollback()
                raise ConflictException(
                    "A vendor with this normalized name or code already exists in the workspace.",
                    code="VENDOR_ALREADY_EXISTS",
                ) from exc

        vcase.status = VendorResolutionStatus.RESOLVED
        vcase.resolved_vendor_id = target_vendor.id
        vcase.save_alias = req.save_alias if req.action == "select_existing" else False
        vcase.resolved_by_user_id = actor.id
        vcase.resolved_at = now
        vcase.resolution_reason = req.reason.strip()

        # Transition held records to VALID and commit each distinct document group
        for rec in held_records:
            rec.status = ImportRecordStatus.VALID
            rec.conflict_reason = None
        db.flush()

        grouped: dict[tuple[str, ...], list[ImportRecord]] = {}
        for rec in held_records:
            key = _group_key_for_record(batch.document_type, rec.normalized_payload or {})
            grouped.setdefault(key, []).append(rec)

        created_docs: list[Any] = []
        for group_recs in grouped.values():
            outcome = self.commit_service._commit_document_group(
                db,
                workspace_id=workspace_id,
                batch_id=vcase.import_batch_id,
                document_type=batch.document_type,
                records=group_recs,
                pre_resolved_vendor_id=target_vendor.id,
            )
            if outcome.get("created_doc") is not None:
                created_docs.append(outcome["created_doc"])
        self._sync_batch_counts(db, batch=batch)
        self.audit_repo.record_event(
            db,
            event_type="vendor.resolution_accepted",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="vendor_resolution_case",
            target_id=str(vcase.id),
            metadata_json={
                "action": req.action,
                "resolved_vendor_id": str(target_vendor.id),
                "save_alias": vcase.save_alias,
                "reason": req.reason.strip(),
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

        for created_doc in created_docs:
            try:
                self.linking_service.link_document(
                    db,
                    workspace_id=workspace_id,
                    document_type=batch.document_type,
                    document=created_doc,
                )
                self.linking_service.back_link_for_document(
                    db,
                    workspace_id=workspace_id,
                    document_type=batch.document_type,
                    document=created_doc,
                )
                db.commit()
            except Exception:
                db.rollback()

        return _serialize_vendor_case(vcase)

    # ------------------------------------------------------------------
    # Document Change Sets
    # ------------------------------------------------------------------

    def list_change_sets(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID | None = None,
        status: ChangeSetStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedDocumentChangeSetsResponse:
        base = select(DocumentChangeSet).where(DocumentChangeSet.workspace_id == workspace_id)
        if batch_id is not None:
            base = base.where(DocumentChangeSet.import_batch_id == batch_id)
        if status is not None:
            base = base.where(DocumentChangeSet.status == status)
        total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            db.scalars(
                base.order_by(DocumentChangeSet.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedDocumentChangeSetsResponse(
            items=[_serialize_change_set(cs) for cs in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_change_set_detail(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        change_set_id: uuid.UUID,
    ) -> DocumentChangeSetDetailResponse:
        cs = db.scalar(
            select(DocumentChangeSet).where(
                DocumentChangeSet.workspace_id == workspace_id,
                DocumentChangeSet.id == change_set_id,
            )
        )
        if cs is None:
            raise NotFoundException("Change set not found.", code="CHANGE_SET_NOT_FOUND")
        records = list(
            db.scalars(
                select(ImportRecord)
                .join(
                    DocumentChangeSetRecord,
                    (DocumentChangeSetRecord.workspace_id == ImportRecord.workspace_id)
                    & (DocumentChangeSetRecord.import_record_id == ImportRecord.id),
                )
                .where(
                    DocumentChangeSetRecord.workspace_id == workspace_id,
                    DocumentChangeSetRecord.change_set_id == cs.id,
                )
                .order_by(ImportRecord.row_number.asc())
            ).all()
        )
        return DocumentChangeSetDetailResponse(
            **_serialize_change_set(cs).model_dump(),
            original_snapshot_json=cs.original_snapshot_json,
            proposed_snapshot_json=cs.proposed_snapshot_json,
            contributing_records=[
                HeldImportRecordSummary(
                    id=r.id,
                    import_file_id=r.import_file_id,
                    row_number=r.row_number,
                    status=r.status,
                    normalized_payload=r.normalized_payload,
                )
                for r in records
            ],
        )

    def resolve_change_set(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        change_set_id: uuid.UUID,
        req: ResolveChangeSetRequest,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> DocumentChangeSetSummaryResponse:
        cs = db.scalar(
            select(DocumentChangeSet)
            .where(
                DocumentChangeSet.workspace_id == workspace_id,
                DocumentChangeSet.id == change_set_id,
            )
            .with_for_update()
        )
        if cs is None:
            raise NotFoundException("Change set not found.", code="CHANGE_SET_NOT_FOUND")
        if cs.status != ChangeSetStatus.PENDING:
            raise ConflictException(
                "Change set has already been resolved.",
                code="CHANGE_SET_ALREADY_RESOLVED",
            )

        records = list(
            db.scalars(
                select(ImportRecord)
                .join(
                    DocumentChangeSetRecord,
                    (DocumentChangeSetRecord.workspace_id == ImportRecord.workspace_id)
                    & (DocumentChangeSetRecord.import_record_id == ImportRecord.id),
                )
                .where(
                    DocumentChangeSetRecord.workspace_id == workspace_id,
                    DocumentChangeSetRecord.change_set_id == cs.id,
                )
                .order_by(ImportRecord.row_number.asc())
                .with_for_update()
            ).all()
        )
        batch = db.scalar(
            select(ImportBatch)
            .where(
                ImportBatch.workspace_id == workspace_id,
                ImportBatch.id == cs.import_batch_id,
            )
            .with_for_update()
        )
        if batch is None:
            raise NotFoundException("Import batch not found.", code="IMPORT_BATCH_NOT_FOUND")

        now = datetime.now(UTC)

        if req.action == "reject":
            cs.status = ChangeSetStatus.REJECTED
            cs.resolved_by_user_id = actor.id
            cs.resolved_at = now
            cs.resolution_reason = req.reason.strip()
            for rec in records:
                rec.status = ImportRecordStatus.DUPLICATE_SKIPPED
                rec.conflict_reason = f"Change set rejected: {req.reason.strip()}"
            self._sync_batch_counts(db, batch=batch)
            self.audit_repo.record_event(
                db,
                event_type="transaction.change_set_rejected",
                actor_user_id=actor.id,
                workspace_id=workspace_id,
                target_type="document_change_set",
                target_id=str(cs.id),
                metadata_json={"reason": req.reason.strip()},
                correlation_id=correlation_id,
                ip_address=ip_address,
            )
            db.commit()
            return _serialize_change_set(cs)

        # Accept: lock target financial document and enforce optimistic revision check
        target_doc = self._lock_target_document(db, workspace_id=workspace_id, cs=cs)
        if target_doc is None:
            raise NotFoundException(
                "Target financial document not found.",
                code="TRANSACTION_NOT_FOUND",
            )
        if target_doc.revision_number != cs.base_revision_number:
            raise ConflictException(
                f"Change set is stale: expected revision {cs.base_revision_number}, "
                f"found {target_doc.revision_number}.",
                code="STALE_CHANGE_SET",
            )

        refs_changed = self._apply_snapshot_to_document(
            db,
            workspace_id=workspace_id,
            batch_id=cs.import_batch_id,
            document_type=cs.document_type,
            doc=target_doc,
            original_snapshot=cs.original_snapshot_json,
            proposed_snapshot=cs.proposed_snapshot_json,
            records=records,
        )

        target_doc.revision_number += 1
        db.flush()

        for rec in records:
            db.add(
                FinancialDocumentRevision(
                    workspace_id=workspace_id,
                    document_type=cs.document_type,
                    document_id=target_doc.id,
                    import_batch_id=cs.import_batch_id,
                    import_record_id=rec.id,
                    revision_number=target_doc.revision_number,
                    change_type=DocumentChangeType.CONFIRMED_UPDATE,
                    snapshot_json=cs.proposed_snapshot_json,
                    confirmed_by_user_id=actor.id,
                    confirmed_at=now,
                )
            )
            rec.status = ImportRecordStatus.PERSISTED
            rec.conflict_reason = None

        cs.status = ChangeSetStatus.ACCEPTED
        cs.resolved_by_user_id = actor.id
        cs.resolved_at = now
        cs.resolution_reason = req.reason.strip()
        self._sync_batch_counts(db, batch=batch)
        self.audit_repo.record_event(
            db,
            event_type="transaction.change_set_accepted",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="document_change_set",
            target_id=str(cs.id),
            metadata_json={
                "document_type": cs.document_type.value,
                "document_id": str(target_doc.id),
                "new_revision_number": target_doc.revision_number,
                "reason": req.reason.strip(),
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()

        if refs_changed:
            try:
                self.linking_service.link_document(
                    db,
                    workspace_id=workspace_id,
                    document_type=cs.document_type,
                    document=target_doc,
                    method=DocumentLinkMethod.RELINK,
                )
                db.commit()
            except Exception:
                db.rollback()
        elif isinstance(target_doc, (GoodsReceipt, Invoice)) and target_doc.purchase_order_id:
            try:
                self.linking_service.link_lines_for_matched_po(
                    db,
                    workspace_id=workspace_id,
                    document_type=cs.document_type,
                    document=target_doc,
                )
                db.commit()
            except Exception:
                db.rollback()

        return _serialize_change_set(cs)

    def _lock_target_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        cs: DocumentChangeSet,
    ) -> PurchaseOrder | GoodsReceipt | Invoice | Payment | None:
        if cs.document_type == FinancialDocumentType.PURCHASE_ORDER:
            return db.scalar(
                select(PurchaseOrder)
                .options(selectinload(PurchaseOrder.lines))
                .where(
                    PurchaseOrder.workspace_id == workspace_id,
                    PurchaseOrder.id == cs.purchase_order_id,
                )
                .with_for_update()
            )
        if cs.document_type == FinancialDocumentType.GOODS_RECEIPT:
            return db.scalar(
                select(GoodsReceipt)
                .options(selectinload(GoodsReceipt.lines))
                .where(
                    GoodsReceipt.workspace_id == workspace_id,
                    GoodsReceipt.id == cs.goods_receipt_id,
                )
                .with_for_update()
            )
        if cs.document_type == FinancialDocumentType.INVOICE:
            return db.scalar(
                select(Invoice)
                .options(selectinload(Invoice.lines))
                .where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.id == cs.invoice_id,
                )
                .with_for_update()
            )
        return db.scalar(
            select(Payment)
            .where(
                Payment.workspace_id == workspace_id,
                Payment.id == cs.payment_id,
            )
            .with_for_update()
        )

    def _apply_snapshot_to_document(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        document_type: FinancialDocumentType,
        doc: PurchaseOrder | GoodsReceipt | Invoice | Payment,
        original_snapshot: dict[str, Any],
        proposed_snapshot: dict[str, Any],
        records: list[ImportRecord],
    ) -> bool:
        """Apply proposed header and line snapshot atomically; return True if link refs changed."""
        orig_h = original_snapshot.get("header", {})
        h = proposed_snapshot.get("header", {})
        lines = proposed_snapshot.get("lines", [])
        rec_by_line = {
            int(r.normalized_payload["line_number"]): r
            for r in records
            if r.normalized_payload and r.normalized_payload.get("line_number") is not None
        }
        primary_rec = records[0]
        refs_changed = False

        if isinstance(doc, PurchaseOrder):
            doc.vendor_code_raw = _norm_str(h.get("vendor_code_raw"))
            doc.vendor_name_raw = str(h.get("vendor_name_raw") or doc.vendor_name_raw)
            doc.currency = str(h.get("currency") or doc.currency)
            doc.total_amount = _to_decimal(h.get("total_amount")) or doc.total_amount
            doc.tax_amount = _to_decimal(h.get("tax_amount"))
            doc.order_date = _to_date(h.get("order_date")) or doc.order_date
            doc.expected_delivery_date = _to_date(h.get("expected_delivery_date"))
            doc.status = str(h.get("status") or doc.status)
            if lines:
                db.execute(
                    delete(PurchaseOrderLine).where(
                        PurchaseOrderLine.workspace_id == workspace_id,
                        PurchaseOrderLine.purchase_order_id == doc.id,
                    )
                )
                db.flush()
                for line in lines:
                    line_rec = rec_by_line.get(int(line["line_number"]), primary_rec)
                    db.add(
                        PurchaseOrderLine(
                            workspace_id=workspace_id,
                            purchase_order_id=doc.id,
                            import_batch_id=batch_id,
                            import_record_id=line_rec.id,
                            line_number=int(line["line_number"]),
                            item_reference=line.get("item_reference"),
                            description=str(line.get("description") or ""),
                            quantity=_to_decimal(line.get("quantity")),
                            unit_of_measure=line.get("unit_of_measure"),
                            unit_price=_to_decimal(line.get("unit_price")),
                            tax_amount=_to_decimal(line.get("tax_amount")),
                            line_total=_to_decimal(line.get("line_total")),
                        )
                    )
        elif isinstance(doc, GoodsReceipt):
            new_po_ref = _norm_str(h.get("po_number_ref"))
            if orig_h.get("po_number_ref") != new_po_ref:
                refs_changed = True
                doc.purchase_order_id = None
            doc.po_number_ref = new_po_ref
            doc.vendor_code_raw = _norm_str(h.get("vendor_code_raw"))
            doc.vendor_name_raw = str(h.get("vendor_name_raw") or doc.vendor_name_raw)
            doc.receipt_date = _to_date(h.get("receipt_date")) or doc.receipt_date
            doc.status = str(h.get("status") or doc.status)
            if lines:
                db.execute(
                    delete(GoodsReceiptLine).where(
                        GoodsReceiptLine.workspace_id == workspace_id,
                        GoodsReceiptLine.goods_receipt_id == doc.id,
                    )
                )
                db.flush()
                for line in lines:
                    line_rec = rec_by_line.get(int(line["line_number"]), primary_rec)
                    db.add(
                        GoodsReceiptLine(
                            workspace_id=workspace_id,
                            goods_receipt_id=doc.id,
                            import_batch_id=batch_id,
                            import_record_id=line_rec.id,
                            line_number=int(line["line_number"]),
                            po_line_number_ref=line.get("po_line_number_ref"),
                            item_reference=line.get("item_reference"),
                            received_quantity=_to_decimal(line.get("received_quantity")),
                            unit_of_measure=line.get("unit_of_measure"),
                            receipt_date=_to_date(line.get("receipt_date")) or doc.receipt_date,
                        )
                    )
        elif isinstance(doc, Invoice):
            new_po_ref = _norm_str(h.get("po_number_ref"))
            new_gr_ref = _norm_str(h.get("gr_number_ref"))
            if orig_h.get("po_number_ref") != new_po_ref:
                refs_changed = True
                doc.purchase_order_id = None
            if orig_h.get("gr_number_ref") != new_gr_ref:
                refs_changed = True
                db.execute(
                    delete(InvoiceGoodsReceiptLink).where(
                        InvoiceGoodsReceiptLink.workspace_id == workspace_id,
                        InvoiceGoodsReceiptLink.invoice_id == doc.id,
                    )
                )
            doc.po_number_ref = new_po_ref
            doc.gr_number_ref = new_gr_ref
            doc.vendor_code_raw = _norm_str(h.get("vendor_code_raw"))
            doc.vendor_name_raw = str(h.get("vendor_name_raw") or doc.vendor_name_raw)
            doc.currency = str(h.get("currency") or doc.currency)
            doc.subtotal_amount = _to_decimal(h.get("subtotal_amount"))
            doc.tax_amount = _to_decimal(h.get("tax_amount"))
            doc.total_amount = _to_decimal(h.get("total_amount")) or doc.total_amount
            doc.invoice_date = _to_date(h.get("invoice_date")) or doc.invoice_date
            doc.due_date = _to_date(h.get("due_date"))
            doc.status = str(h.get("status") or doc.status)
            if h.get("document_subtype"):
                doc.document_subtype = InvoiceSubtype(h["document_subtype"])
                doc.financial_direction = (
                    FinancialDirection.CREDIT
                    if doc.document_subtype == InvoiceSubtype.CREDIT_NOTE
                    else FinancialDirection.DEBIT
                )
            if lines:
                db.execute(
                    delete(InvoiceLine).where(
                        InvoiceLine.workspace_id == workspace_id,
                        InvoiceLine.invoice_id == doc.id,
                    )
                )
                db.flush()
                for line in lines:
                    line_rec = rec_by_line.get(int(line["line_number"]), primary_rec)
                    db.add(
                        InvoiceLine(
                            workspace_id=workspace_id,
                            invoice_id=doc.id,
                            import_batch_id=batch_id,
                            import_record_id=line_rec.id,
                            line_number=int(line["line_number"]),
                            po_line_number_ref=line.get("po_line_number_ref"),
                            description=str(line.get("description") or ""),
                            quantity=_to_decimal(line.get("quantity")),
                            unit_price=_to_decimal(line.get("unit_price")),
                            tax_amount=_to_decimal(line.get("tax_amount")),
                            line_total=_to_decimal(line.get("line_total")),
                        )
                    )
        else:
            assert isinstance(doc, Payment)
            new_inv_ref = _norm_str(h.get("invoice_number_ref"))
            if orig_h.get("invoice_number_ref") != new_inv_ref:
                refs_changed = True
                doc.invoice_id = None
            doc.invoice_number_ref = new_inv_ref
            doc.vendor_code_raw = _norm_str(h.get("vendor_code_raw"))
            doc.vendor_name_raw = str(h.get("vendor_name_raw") or doc.vendor_name_raw)
            doc.currency = str(h.get("currency") or doc.currency)
            doc.amount = _to_decimal(h.get("amount")) or doc.amount
            doc.payment_date = _to_date(h.get("payment_date")) or doc.payment_date
            doc.payment_method = _norm_str(h.get("payment_method"))
            doc.status = str(h.get("status") or doc.status)

        return refs_changed

    def _sync_batch_counts(self, db: Session, *, batch: ImportBatch) -> None:
        counts = self.commit_repo.recompute_batch_counts(
            db, workspace_id=batch.workspace_id, batch_id=batch.id
        )
        batch.total_rows = counts["total_rows"]
        batch.valid_rows = counts["valid_rows"]
        batch.invalid_rows = counts["invalid_rows"]
        batch.persisted_rows = counts["persisted_rows"]
        batch.skipped_rows = counts["skipped_rows"]
        batch.conflict_rows = counts["conflict_rows"]
