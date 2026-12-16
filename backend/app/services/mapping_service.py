"""Service layer for file parsing, mapping suggestions, and reusable templates."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
)
from app.core.storage import FileStorageBackend, StorageError, get_file_storage
from app.models.financial_enums import FinancialDocumentType
from app.models.imports import ColumnMapping, ImportFile
from app.models.user import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.mapping_repo import MappingRepository
from app.schemas.mappings import (
    CanonicalFieldResponse,
    ColumnMappingSuggestionResponse,
    HeaderDetectionResponse,
    MappingTemplateSummaryResponse,
    MatchingTemplateCandidateResponse,
    PaginatedMappingTemplatesResponse,
    ParsedColumnResponse,
    ParsedFilePreviewResponse,
    ParsedRowResponse,
    ParsedWorksheetResponse,
    ParserWarningResponse,
    SavedFileMappingResponse,
    SaveFileMappingRequest,
    UpdateMappingTemplateRequest,
)
from app.services.parsers.canonical_fields import (
    get_canonical_fields,
    validate_field_mappings,
)
from app.services.parsers.csv_parser import parse_csv_stream
from app.services.parsers.header_detection import detect_header_row
from app.services.parsers.mapping_engine import (
    normalize_column_name,
    suggest_column_mappings,
)
from app.services.parsers.models import ParsedFileResult
from app.services.parsers.xlsx_parser import parse_xlsx_stream


def _serialize_template(mapping: ColumnMapping) -> MappingTemplateSummaryResponse:
    payload = mapping.mapping_json or {}
    return MappingTemplateSummaryResponse(
        id=mapping.id,
        workspace_id=mapping.workspace_id,
        document_type=mapping.document_type,
        name=mapping.name or "",
        is_default=mapping.is_default,
        header_row_number=int(payload.get("header_row_number") or 1),
        worksheet_name=payload.get("worksheet_name"),
        delimiter=payload.get("delimiter"),
        field_mappings=dict(payload.get("field_mappings") or {}),
        source_columns_signature=list(payload.get("source_columns_signature") or []),
        created_at=mapping.created_at,
        updated_at=mapping.updated_at,
    )


def _serialize_saved_mapping(
    mapping: ColumnMapping,
    *,
    file_id: uuid.UUID,
) -> SavedFileMappingResponse:
    payload = mapping.mapping_json or {}
    return SavedFileMappingResponse(
        id=mapping.id,
        file_id=file_id,
        document_type=mapping.document_type,
        is_template=mapping.is_template,
        template_name=mapping.name if mapping.is_template else None,
        is_default=mapping.is_default,
        worksheet_name=payload.get("worksheet_name"),
        header_row_number=int(payload.get("header_row_number") or 1),
        delimiter=payload.get("delimiter"),
        field_mappings=dict(payload.get("field_mappings") or {}),
        unmapped_columns=list(payload.get("unmapped_columns") or []),
        updated_at=mapping.updated_at,
    )


class MappingService:
    """Orchestrates secure file parsing, deterministic mapping, and template reuse."""

    def __init__(
        self,
        *,
        mapping_repo: MappingRepository | None = None,
        audit_repo: AuditRepository | None = None,
        storage: FileStorageBackend | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.mapping_repo = mapping_repo or MappingRepository()
        self.audit_repo = audit_repo or AuditRepository()
        self.settings = settings or get_settings()
        self._storage = storage

    def _get_storage(self) -> FileStorageBackend:
        return self._storage if self._storage is not None else get_file_storage(self.settings)

    def _get_file_or_404(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
    ) -> ImportFile:
        import_file = self.mapping_repo.get_file_with_batch(
            db,
            workspace_id=workspace_id,
            file_id=file_id,
        )
        if import_file is None:
            raise NotFoundException(
                "Import file not found.",
                code="IMPORT_FILE_NOT_FOUND",
            )
        return import_file

    def _parse_stored_file(
        self,
        import_file: ImportFile,
        *,
        document_type: FinancialDocumentType,
        worksheet_name: str | None = None,
        header_row_number: int | None = None,
        delimiter: str | None = None,
    ) -> ParsedFileResult:
        storage = self._get_storage()
        try:
            stream = storage.open_file(import_file.storage_key)
        except StorageError as exc:
            raise NotFoundException(
                "Stored file bytes are unavailable in private storage.",
                code="STORAGE_OBJECT_NOT_FOUND",
            ) from exc

        is_xlsx = import_file.original_filename.lower().endswith(".xlsx") or (
            "spreadsheetml" in import_file.content_type.lower()
        )
        try:
            with stream:
                if is_xlsx:
                    return parse_xlsx_stream(
                        stream,
                        file_id=import_file.id,
                        worksheet_name=worksheet_name,
                        header_row_number=header_row_number,
                        header_detector=lambda rows: detect_header_row(
                            rows,
                            document_type=document_type,
                        ),
                        header_scan_rows=self.settings.HEADER_SCAN_ROWS,
                        max_parse_rows=self.settings.MAX_PARSE_ROWS,
                        max_preview_rows=self.settings.MAX_PARSE_PREVIEW_ROWS,
                        max_columns=self.settings.MAX_PARSE_COLUMNS,
                    )
                return parse_csv_stream(
                    stream,
                    file_id=import_file.id,
                    delimiter=delimiter,
                    header_row_number=header_row_number,
                    header_detector=lambda rows: detect_header_row(
                        rows,
                        document_type=document_type,
                    ),
                    header_scan_rows=self.settings.HEADER_SCAN_ROWS,
                    max_parse_rows=self.settings.MAX_PARSE_ROWS,
                    max_preview_rows=self.settings.MAX_PARSE_PREVIEW_ROWS,
                    max_columns=self.settings.MAX_PARSE_COLUMNS,
                )
        finally:
            pass

    def _rank_matching_templates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType,
        parsed: ParsedFileResult,
    ) -> list[MatchingTemplateCandidateResponse]:
        templates, _ = self.mapping_repo.list_templates(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            limit=50,
            offset=0,
        )
        if not templates or not parsed.columns:
            return []

        file_cols_raw = {col.display_name for col in parsed.columns}
        file_cols_norm = {
            normalize_column_name(col.raw_name or col.display_name)
            for col in parsed.columns
            if not col.is_blank_header
        }

        candidates: list[MatchingTemplateCandidateResponse] = []
        for tmpl in templates:
            payload = tmpl.mapping_json or {}
            sig_cols = [
                str(c) for c in (payload.get("source_columns_signature") or []) if str(c).strip()
            ]
            field_mappings: dict[str, str] = dict(payload.get("field_mappings") or {})
            mapped_sources = set(field_mappings.values())
            if not sig_cols and mapped_sources:
                sig_cols = sorted(mapped_sources)
            if not sig_cols:
                continue

            tmpl_norm = {normalize_column_name(c) for c in sig_cols if normalize_column_name(c)}
            if not tmpl_norm:
                continue

            overlap = len(file_cols_norm & tmpl_norm)
            union = len(file_cols_norm | tmpl_norm)
            similarity = round(overlap / union, 3) if union > 0 else 0.0
            exact_mapped = bool(mapped_sources) and mapped_sources.issubset(file_cols_raw)

            if exact_mapped or similarity >= 0.45:
                candidates.append(
                    MatchingTemplateCandidateResponse(
                        template=_serialize_template(tmpl),
                        similarity_score=similarity,
                        matched_source_columns=overlap,
                        total_template_columns=len(tmpl_norm),
                        is_exact_structure_match=exact_mapped,
                    )
                )

        candidates.sort(
            key=lambda c: (
                not c.is_exact_structure_match,
                -c.similarity_score,
                not c.template.is_default,
            )
        )
        return candidates[:10]

    def parse_file_for_preview(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
        worksheet_name: str | None = None,
        header_row_number: int | None = None,
        delimiter: str | None = None,
    ) -> ParsedFilePreviewResponse:
        import_file = self._get_file_or_404(
            db,
            workspace_id=workspace_id,
            file_id=file_id,
        )
        document_type = import_file.import_batch.document_type

        saved_mapping_obj: ColumnMapping | None = None
        if import_file.column_mapping_id is not None:
            saved_mapping_obj = self.mapping_repo.get_mapping_for_workspace(
                db,
                workspace_id=workspace_id,
                mapping_id=import_file.column_mapping_id,
            )

        # If caller did not specify overrides, restore saved worksheet/header/delimiter
        eff_ws = worksheet_name
        eff_hdr = header_row_number
        eff_delim = delimiter
        if saved_mapping_obj is not None:
            saved_json = saved_mapping_obj.mapping_json or {}
            if eff_ws is None:
                eff_ws = saved_json.get("worksheet_name")
            if eff_hdr is None and saved_json.get("header_row_number"):
                eff_hdr = int(saved_json["header_row_number"])
            if eff_delim is None:
                eff_delim = saved_json.get("delimiter")

        parsed = self._parse_stored_file(
            import_file,
            document_type=document_type,
            worksheet_name=eff_ws,
            header_row_number=eff_hdr,
            delimiter=eff_delim,
        )

        suggestions = suggest_column_mappings(
            parsed.columns,
            document_type=document_type,
        )
        matching_templates = self._rank_matching_templates(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            parsed=parsed,
        )
        canonical_fields = [
            CanonicalFieldResponse(
                name=spec.name,
                label=spec.label,
                level=spec.level,
                required_mode=spec.required_mode,
                expected_type=spec.expected_type,
                description=spec.description,
            )
            for spec in get_canonical_fields(document_type)
        ]

        return ParsedFilePreviewResponse(
            file_id=import_file.id,
            import_batch_id=import_file.import_batch_id,
            original_filename=import_file.original_filename,
            document_type=document_type,
            format=parsed.format,
            encoding=parsed.encoding,
            delimiter=parsed.delimiter,
            worksheets=[
                ParsedWorksheetResponse(
                    name=w.name,
                    index=w.index,
                    is_hidden=w.is_hidden,
                    is_empty=w.is_empty,
                )
                for w in parsed.worksheets
            ],
            selected_worksheet=parsed.selected_worksheet,
            header_detection=HeaderDetectionResponse(
                selected_row_number=parsed.header_detection.selected_row_number,
                confidence=parsed.header_detection.confidence,
                reason=parsed.header_detection.reason,
                candidate_rows=parsed.header_detection.candidate_rows,
            ),
            columns=[
                ParsedColumnResponse(
                    position=c.position,
                    raw_name=c.raw_name,
                    display_name=c.display_name,
                    is_blank_header=c.is_blank_header,
                    is_duplicate_header=c.is_duplicate_header,
                    sample_values=c.sample_values,
                )
                for c in parsed.columns
            ],
            preview_rows=[
                ParsedRowResponse(
                    source_row_number=r.source_row_number,
                    cells=r.cells,
                    raw_values=r.raw_values,
                    has_column_mismatch=r.has_column_mismatch,
                )
                for r in parsed.preview_rows
            ],
            total_data_rows=parsed.total_data_rows,
            empty_row_count=parsed.empty_row_count,
            warnings=[
                ParserWarningResponse(
                    code=w.code,
                    message=w.message,
                    source_row_number=w.source_row_number,
                )
                for w in parsed.warnings
            ],
            canonical_fields=canonical_fields,
            suggestions=[
                ColumnMappingSuggestionResponse(
                    source_column=s.source_column,
                    position=s.position,
                    suggested_canonical_field=s.suggested_canonical_field,
                    confidence=s.confidence,
                    match_method=s.match_method,
                    requires_confirmation=s.requires_confirmation,
                    candidate_fields=s.candidate_fields,
                )
                for s in suggestions
            ],
            matching_templates=matching_templates,
            saved_mapping=(
                _serialize_saved_mapping(saved_mapping_obj, file_id=import_file.id)
                if saved_mapping_obj is not None
                else None
            ),
        )

    def save_file_mapping(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        file_id: uuid.UUID,
        actor: User,
        payload: SaveFileMappingRequest,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> SavedFileMappingResponse:
        import_file = self._get_file_or_404(
            db,
            workspace_id=workspace_id,
            file_id=file_id,
        )
        document_type = import_file.import_batch.document_type

        parsed = self._parse_stored_file(
            import_file,
            document_type=document_type,
            worksheet_name=payload.worksheet_name,
            header_row_number=payload.header_row_number,
            delimiter=payload.delimiter,
        )
        if not parsed.columns:
            raise BadRequestException(
                "Selected worksheet or header row contains no columns to map.",
                code="NO_COLUMNS_FOUND",
            )

        source_cols = [c.display_name for c in parsed.columns]
        validate_field_mappings(
            document_type,
            payload.field_mappings,
            set(source_cols),
        )

        mapped_source_set = set(payload.field_mappings.values())
        unmapped_columns = [c for c in source_cols if c not in mapped_source_set]

        mapping_json: dict[str, Any] = {
            "schema_version": 1,
            "worksheet_name": parsed.selected_worksheet,
            "header_row_number": payload.header_row_number,
            "delimiter": parsed.delimiter,
            "source_columns_signature": source_cols,
            "field_mappings": dict(payload.field_mappings),
            "unmapped_columns": unmapped_columns,
        }

        target_mapping: ColumnMapping | None = None

        if payload.save_as_template_name is not None:
            existing_by_name = self.mapping_repo.get_template_by_name(
                db,
                workspace_id=workspace_id,
                document_type=document_type,
                name=payload.save_as_template_name,
            )
            if existing_by_name is not None:
                raise ConflictException(
                    f"A mapping template named '{payload.save_as_template_name}' already exists for {document_type.value}.",
                    code="TEMPLATE_NAME_CONFLICT",
                )
            if payload.is_default:
                self.mapping_repo.clear_default_templates(
                    db,
                    workspace_id=workspace_id,
                    document_type=document_type,
                )
            target_mapping = self.mapping_repo.create_mapping(
                db,
                workspace_id=workspace_id,
                created_by_user_id=actor.id,
                document_type=document_type,
                name=payload.save_as_template_name,
                mapping_json=mapping_json,
                is_template=True,
                is_default=payload.is_default,
            )
            db.flush()
        elif payload.column_mapping_id is not None:
            candidate = self.mapping_repo.get_mapping_for_workspace(
                db,
                workspace_id=workspace_id,
                mapping_id=payload.column_mapping_id,
            )
            if candidate is None:
                raise NotFoundException(
                    "Referenced column mapping was not found in this workspace.",
                    code="MAPPING_NOT_FOUND",
                )
            if candidate.document_type != document_type:
                raise BadRequestException(
                    "Column mapping document type does not match the import batch.",
                    code="MAPPING_DOCUMENT_TYPE_MISMATCH",
                )
            if candidate.is_template:
                # Apply template directly if field_mappings match; otherwise save a file-specific override
                candidate_fields = dict((candidate.mapping_json or {}).get("field_mappings") or {})
                if candidate_fields == payload.field_mappings:
                    target_mapping = candidate
                else:
                    target_mapping = self.mapping_repo.create_mapping(
                        db,
                        workspace_id=workspace_id,
                        created_by_user_id=actor.id,
                        document_type=document_type,
                        name=None,
                        mapping_json=mapping_json,
                        is_template=False,
                        is_default=False,
                    )
                    db.flush()
            else:
                candidate.mapping_json = mapping_json
                target_mapping = candidate
        else:
            existing_linked: ColumnMapping | None = None
            if import_file.column_mapping_id is not None:
                existing_linked = self.mapping_repo.get_mapping_for_workspace(
                    db,
                    workspace_id=workspace_id,
                    mapping_id=import_file.column_mapping_id,
                )
            if existing_linked is not None and not existing_linked.is_template:
                existing_linked.mapping_json = mapping_json
                target_mapping = existing_linked
            else:
                target_mapping = self.mapping_repo.create_mapping(
                    db,
                    workspace_id=workspace_id,
                    created_by_user_id=actor.id,
                    document_type=document_type,
                    name=None,
                    mapping_json=mapping_json,
                    is_template=False,
                    is_default=False,
                )
                db.flush()

        import_file.column_mapping_id = target_mapping.id

        self.audit_repo.record_event(
            db,
            event_type="import.mapping_saved",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="import_file",
            target_id=str(import_file.id),
            metadata_json={
                "column_mapping_id": str(target_mapping.id),
                "is_template": target_mapping.is_template,
                "template_name": target_mapping.name,
                "mapped_field_count": len(payload.field_mappings),
                "header_row_number": payload.header_row_number,
                "worksheet_name": parsed.selected_worksheet,
            },
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(target_mapping)
        return _serialize_saved_mapping(target_mapping, file_id=import_file.id)

    def list_templates(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        document_type: FinancialDocumentType | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedMappingTemplatesResponse:
        templates, total = self.mapping_repo.list_templates(
            db,
            workspace_id=workspace_id,
            document_type=document_type,
            limit=limit,
            offset=offset,
        )
        return PaginatedMappingTemplatesResponse(
            items=[_serialize_template(t) for t in templates],
            total=total,
            limit=limit,
            offset=offset,
        )

    def update_template(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        mapping_id: uuid.UUID,
        actor: User,
        payload: UpdateMappingTemplateRequest,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> MappingTemplateSummaryResponse:
        template = self.mapping_repo.get_mapping_for_workspace(
            db,
            workspace_id=workspace_id,
            mapping_id=mapping_id,
        )
        if template is None or not template.is_template:
            raise NotFoundException(
                "Mapping template not found.",
                code="TEMPLATE_NOT_FOUND",
            )

        if payload.name is not None and payload.name.lower() != (template.name or "").lower():
            dup = self.mapping_repo.get_template_by_name(
                db,
                workspace_id=workspace_id,
                document_type=template.document_type,
                name=payload.name,
            )
            if dup is not None and dup.id != template.id:
                raise ConflictException(
                    f"A mapping template named '{payload.name}' already exists.",
                    code="TEMPLATE_NAME_CONFLICT",
                )
            template.name = payload.name

        if payload.is_default is not None:
            if payload.is_default:
                self.mapping_repo.clear_default_templates(
                    db,
                    workspace_id=workspace_id,
                    document_type=template.document_type,
                    exclude_id=template.id,
                )
            template.is_default = payload.is_default

        if payload.field_mappings is not None:
            current_json = dict(template.mapping_json or {})
            sig = set(current_json.get("source_columns_signature") or payload.field_mappings.values())
            validate_field_mappings(template.document_type, payload.field_mappings, sig)
            current_json["field_mappings"] = dict(payload.field_mappings)
            template.mapping_json = current_json

        self.audit_repo.record_event(
            db,
            event_type="import.template_updated",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="column_mapping",
            target_id=str(template.id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(template)
        return _serialize_template(template)

    def delete_template(
        self,
        db: Session,
        *,
        workspace_id: uuid.UUID,
        mapping_id: uuid.UUID,
        actor: User,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        template = self.mapping_repo.get_mapping_for_workspace(
            db,
            workspace_id=workspace_id,
            mapping_id=mapping_id,
        )
        if template is None or not template.is_template:
            raise NotFoundException(
                "Mapping template not found.",
                code="TEMPLATE_NOT_FOUND",
            )

        ref_count = self.mapping_repo.count_files_referencing_mapping(
            db,
            workspace_id=workspace_id,
            mapping_id=template.id,
        )
        if ref_count > 0:
            raise ConflictException(
                "Cannot delete template while it is linked to existing import files.",
                code="TEMPLATE_IN_USE",
            )

        self.mapping_repo.delete_mapping(db, template)
        self.audit_repo.record_event(
            db,
            event_type="import.template_deleted",
            actor_user_id=actor.id,
            workspace_id=workspace_id,
            target_type="column_mapping",
            target_id=str(mapping_id),
            correlation_id=correlation_id,
            ip_address=ip_address,
        )
        db.commit()
