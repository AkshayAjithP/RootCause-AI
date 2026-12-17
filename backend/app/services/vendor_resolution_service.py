"""Deterministic workspace-scoped vendor resolution service (WP-06.2)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.financial_enums import ImportRecordStatus, VendorResolutionStatus
from app.models.imports import (
    ImportRecord,
    Vendor,
    VendorAlias,
    VendorResolutionCase,
)
from app.repositories.vendor_repo import VendorRepository

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_TRIM_RE = re.compile(r"^[\s.,;:'\"-]+|[\s.,;:'\"-]+$")


def normalize_vendor_name(raw_name: str | None) -> str:
    """Conservatively normalize vendor names without fuzzy merging."""
    if not raw_name:
        return ""
    cleaned = _WHITESPACE_RE.sub(" ", raw_name).strip()
    cleaned = _PUNCT_TRIM_RE.sub("", cleaned)
    return cleaned.casefold()


def normalize_vendor_code(raw_code: str | None) -> str | None:
    """Normalize external vendor code by trimming whitespace (None if empty)."""
    if raw_code is None:
        return None
    stripped = raw_code.strip()
    return stripped or None


@dataclass(frozen=True)
class VendorResolutionOutcome:
    """Result of resolving a document group's vendor within a workspace."""

    resolved: bool
    vendor: Vendor | None = None
    resolution_case: VendorResolutionCase | None = None
    ambiguity_reason: str | None = None


class VendorResolutionService:
    """Resolves vendor identities deterministically without fuzzy auto-merging."""

    def __init__(self, *, vendor_repo: VendorRepository | None = None) -> None:
        self.vendor_repo = vendor_repo or VendorRepository()

    def resolve_for_records(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        vendor_code_raw: str | None,
        vendor_name_raw: str | None,
        records: list[ImportRecord],
    ) -> VendorResolutionOutcome:
        """Resolve a vendor or hold records in a VendorResolutionCase if ambiguous."""
        code = normalize_vendor_code(vendor_code_raw)
        name_display = vendor_name_raw.strip() if vendor_name_raw else None
        norm_name = normalize_vendor_name(name_display)

        if not code and not norm_name:
            return self._hold_ambiguous(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                vendor_code_raw=None,
                vendor_name_raw=None,
                ambiguity_reason="Missing both vendor code and vendor name.",
                candidate_ids=[],
                records=records,
            )

        # 1. Exact vendor_code lookup
        vendor_by_code = (
            self.vendor_repo.get_vendor_by_code(db, workspace_id=workspace_id, vendor_code=code)
            if code
            else None
        )
        # 2. Exact normalized_name & confirmed VendorAlias lookup
        vendor_by_name = (
            self.vendor_repo.get_vendor_by_normalized_name(
                db, workspace_id=workspace_id, normalized_name=norm_name
            )
            if norm_name
            else None
        )
        alias_match: VendorAlias | None = (
            self.vendor_repo.get_alias_by_normalized(
                db, workspace_id=workspace_id, normalized_alias=norm_name
            )
            if (norm_name and vendor_by_name is None)
            else None
        )
        vendor_by_alias = (
            self.vendor_repo.get_vendor_by_id(
                db, workspace_id=workspace_id, vendor_id=alias_match.vendor_id
            )
            if alias_match is not None
            else None
        )
        name_matched_vendor = vendor_by_name or vendor_by_alias

        # Case A: Code matched an existing vendor
        if vendor_by_code is not None:
            if not norm_name:
                return VendorResolutionOutcome(resolved=True, vendor=vendor_by_code)
            if name_matched_vendor is not None and name_matched_vendor.id == vendor_by_code.id:
                return VendorResolutionOutcome(resolved=True, vendor=vendor_by_code)

            candidates = [str(vendor_by_code.id)]
            if name_matched_vendor is not None and name_matched_vendor.id != vendor_by_code.id:
                candidates.append(str(name_matched_vendor.id))
                reason = (
                    f"Vendor code '{code}' matches '{vendor_by_code.canonical_name}', "
                    f"but vendor name '{name_display}' matches a different vendor "
                    f"'{name_matched_vendor.canonical_name}'."
                )
            else:
                reason = (
                    f"Vendor code '{code}' matches '{vendor_by_code.canonical_name}', "
                    f"which conflicts with incoming vendor name '{name_display}'."
                )
            return self._hold_ambiguous(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                vendor_code_raw=code,
                vendor_name_raw=name_display,
                ambiguity_reason=reason,
                candidate_ids=candidates,
                records=records,
            )

        # Case B: Code provided, not found in workspace, but name/alias matched an existing vendor
        if code and name_matched_vendor is not None:
            if name_matched_vendor.vendor_code:
                reason = (
                    f"Vendor name '{name_display}' matches '{name_matched_vendor.canonical_name}' "
                    f"(existing code '{name_matched_vendor.vendor_code}'), which conflicts with "
                    f"incoming vendor code '{code}'."
                )
            else:
                reason = (
                    f"Vendor name '{name_display}' matches '{name_matched_vendor.canonical_name}' "
                    f"(currently without vendor code), while incoming row specifies code '{code}'. "
                    "Explicit confirmation is required before binding."
                )
            return self._hold_ambiguous(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                vendor_code_raw=code,
                vendor_name_raw=name_display,
                ambiguity_reason=reason,
                candidate_ids=[str(name_matched_vendor.id)],
                records=records,
            )

        # Case C: No code (or code unused), exact name or confirmed alias matched
        if name_matched_vendor is not None:
            return VendorResolutionOutcome(resolved=True, vendor=name_matched_vendor)

        # Case D: Unambiguous new vendor creation (requires non-empty canonical name)
        if not norm_name or not name_display:
            return self._hold_ambiguous(
                db,
                workspace_id=workspace_id,
                batch_id=batch_id,
                vendor_code_raw=code,
                vendor_name_raw=None,
                ambiguity_reason=(
                    f"Unknown vendor code '{code}' cannot create a new vendor without a vendor name."
                ),
                candidate_ids=[],
                records=records,
            )

        vendor = self._create_vendor_idempotent(
            db,
            workspace_id=workspace_id,
            vendor_code=code,
            canonical_name=name_display,
            normalized_name=norm_name,
        )
        return VendorResolutionOutcome(resolved=True, vendor=vendor)

    def _create_vendor_idempotent(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        vendor_code: str | None,
        canonical_name: str,
        normalized_name: str,
    ) -> Vendor:
        """Create a workspace-scoped vendor safely under concurrent commits."""
        try:
            with db.begin_nested():
                vendor = Vendor(
                    workspace_id=workspace_id,
                    vendor_code=vendor_code,
                    canonical_name=canonical_name[:255],
                    normalized_name=normalized_name[:255],
                    is_active=True,
                )
                db.add(vendor)
                db.flush()
                return vendor
        except IntegrityError:
            if vendor_code:
                existing = self.vendor_repo.get_vendor_by_code(
                    db, workspace_id=workspace_id, vendor_code=vendor_code
                )
                if existing is not None:
                    return existing
            existing_by_name = self.vendor_repo.get_vendor_by_normalized_name(
                db, workspace_id=workspace_id, normalized_name=normalized_name
            )
            if existing_by_name is not None:
                return existing_by_name
            raise

    def _hold_ambiguous(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        batch_id: uuid.UUID,
        vendor_code_raw: str | None,
        vendor_name_raw: str | None,
        ambiguity_reason: str,
        candidate_ids: list[str],
        records: list[ImportRecord],
    ) -> VendorResolutionOutcome:
        case = self.vendor_repo.find_pending_case(
            db,
            workspace_id=workspace_id,
            batch_id=batch_id,
            vendor_code_raw=vendor_code_raw,
            vendor_name_raw=vendor_name_raw,
        )
        if case is None:
            case = VendorResolutionCase(
                workspace_id=workspace_id,
                import_batch_id=batch_id,
                vendor_code_raw=vendor_code_raw,
                vendor_name_raw=vendor_name_raw,
                ambiguity_reason=ambiguity_reason,
                candidate_vendor_ids_json=candidate_ids,
                status=VendorResolutionStatus.PENDING,
            )
            db.add(case)
            db.flush()

        for rec in records:
            rec.status = ImportRecordStatus.CONFLICT_PENDING
            rec.conflict_reason = ambiguity_reason
            self.vendor_repo.link_record_to_case_if_absent(
                db, workspace_id=workspace_id, case_id=case.id, record=rec
            )

        return VendorResolutionOutcome(
            resolved=False,
            resolution_case=case,
            ambiguity_reason=ambiguity_reason,
        )
