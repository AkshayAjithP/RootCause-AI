"""SQLAlchemy ORM models for vendors, column mappings, import batches, files, records, and issues."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.financial_enums import (
    FinancialDocumentType,
    ImportBatchStatus,
    ImportRecordStatus,
    StorageProvider,
    ValidationSeverity,
    VendorResolutionStatus,
)

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.workspace import Workspace


def _str_enum(enum_cls: type, length: int = 32) -> SAEnum:
    return SAEnum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda cls: [member.value for member in cls],
        length=length,
    )


class Vendor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Workspace-scoped vendor master preventing ambiguous vendor name merges."""

    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_vendors_workspace_id_id"),
        UniqueConstraint(
            "workspace_id",
            "normalized_name",
            name="uq_vendors_workspace_normalized_name",
        ),
        Index(
            "ix_vendors_workspace_vendor_code_unique",
            "workspace_id",
            "vendor_code",
            unique=True,
            postgresql_where=text("vendor_code IS NOT NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )

    workspace: Mapped["Workspace"] = relationship()


class ColumnMapping(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Reusable workspace-scoped column mapping template for CSV/Excel imports."""

    __tablename__ = "column_mappings"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_column_mappings_workspace_id_id"),
        UniqueConstraint(
            "workspace_id",
            "document_type",
            "name",
            name="uq_column_mappings_workspace_doc_name",
        ),
        CheckConstraint(
            "document_type IN ('purchase_order', 'goods_receipt', 'invoice', 'payment')",
            name="valid_mapping_document_type",
        ),
        CheckConstraint(
            "(is_template = false) OR (name IS NOT NULL AND char_length(btrim(name)) > 0)",
            name="template_requires_name",
        ),
        CheckConstraint(
            "(is_default = false) OR (is_template = true)",
            name="default_requires_template",
        ),
        Index(
            "ix_column_mappings_workspace_doc_template",
            "workspace_id",
            "document_type",
            "is_template",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_type: Mapped[FinancialDocumentType] = mapped_column(
        _str_enum(FinancialDocumentType),
        nullable=False,
    )
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mapping_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    is_template: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    workspace: Mapped["Workspace"] = relationship()
    created_by_user: Mapped["User"] = relationship()


class ImportBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Logical financial data import job scoped to a single workspace."""

    __tablename__ = "import_batches"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        CheckConstraint(
            "document_type IN ('purchase_order', 'goods_receipt', 'invoice', 'payment')",
            name="valid_batch_document_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'validating', 'validated', 'importing', 'completed', 'completed_with_errors', 'failed')",
            name="valid_import_batch_status",
        ),
        CheckConstraint("total_rows >= 0", name="non_negative_total_rows"),
        CheckConstraint("valid_rows >= 0", name="non_negative_valid_rows"),
        CheckConstraint("invalid_rows >= 0", name="non_negative_invalid_rows"),
        CheckConstraint("persisted_rows >= 0", name="non_negative_persisted_rows"),
        CheckConstraint("skipped_rows >= 0", name="non_negative_skipped_rows"),
        CheckConstraint("conflict_rows >= 0", name="non_negative_conflict_rows"),
        Index("ix_import_batches_workspace_status_created", "workspace_id", "status", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_type: Mapped[FinancialDocumentType] = mapped_column(
        _str_enum(FinancialDocumentType),
        nullable=False,
    )
    status: Mapped[ImportBatchStatus] = mapped_column(
        _str_enum(ImportBatchStatus),
        nullable=False,
        default=ImportBatchStatus.PENDING,
        server_default=text("'pending'"),
    )
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    persisted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    skipped_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    conflict_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    workspace: Mapped["Workspace"] = relationship()
    uploaded_by_user: Mapped["User"] = relationship()
    files: Mapped[list["ImportFile"]] = relationship(
        back_populates="import_batch",
        cascade="all, delete-orphan",
    )


class ImportFile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Metadata and private object-storage pointer for an uploaded import file."""

    __tablename__ = "import_files"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "column_mapping_id"],
            ["column_mappings.workspace_id", "column_mappings.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("file_size_bytes > 0", name="positive_file_size_bytes"),
        CheckConstraint("char_length(file_hash) = 64", name="valid_file_hash_length"),
        CheckConstraint("storage_provider IN ('local', 'gcs')", name="valid_storage_provider"),
        Index("ix_import_files_workspace_file_hash", "workspace_id", "file_hash"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    column_mapping_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_provider: Mapped[StorageProvider] = mapped_column(
        _str_enum(StorageProvider),
        nullable=False,
        default=StorageProvider.LOCAL,
        server_default=text("'local'"),
    )
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)

    import_batch: Mapped["ImportBatch"] = relationship(
        back_populates="files",
        overlaps="records",
    )
    records: Mapped[list["ImportRecord"]] = relationship(
        back_populates="import_file",
        cascade="all, delete-orphan",
        overlaps="import_batch",
    )


class ImportRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable source row captured from an import file for full lineage and conflict review."""

    __tablename__ = "import_records"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("import_file_id", "row_number"),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_file_id"],
            ["import_files.workspace_id", "import_files.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "superseded_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("row_number >= 1", name="positive_row_number"),
        CheckConstraint("char_length(row_hash) = 64", name="valid_row_hash_length"),
        CheckConstraint(
            "status IN ('pending', 'valid', 'invalid', 'persisted', 'duplicate_skipped', 'conflict_pending', 'superseded')",
            name="valid_import_record_status",
        ),
        Index("ix_import_records_batch_status", "import_batch_id", "status"),
        Index("ix_import_records_workspace_row_hash", "workspace_id", "row_hash"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_file_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    normalized_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    status: Mapped[ImportRecordStatus] = mapped_column(
        _str_enum(ImportRecordStatus),
        nullable=False,
        default=ImportRecordStatus.PENDING,
        server_default=text("'pending'"),
    )
    conflict_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    superseded_record_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    import_file: Mapped["ImportFile"] = relationship(
        back_populates="records",
        overlaps="import_batch",
    )
    validation_issues: Mapped[list["ValidationIssue"]] = relationship(
        back_populates="import_record",
        overlaps="import_batch",
    )


class ValidationIssue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized validation error or warning raised during file or row validation."""

    __tablename__ = "validation_issues"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "severity IN ('error', 'warning')",
            name="valid_validation_severity",
        ),
        Index("ix_validation_issues_batch_severity", "import_batch_id", "severity"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    severity: Mapped[ValidationSeverity] = mapped_column(
        _str_enum(ValidationSeverity),
        nullable=False,
    )
    issue_code: Mapped[str] = mapped_column(String(64), nullable=False)
    field_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    raw_value: Mapped[str | None] = mapped_column(String(500), nullable=True)

    import_record: Mapped["ImportRecord | None"] = relationship(
        back_populates="validation_issues",
        overlaps="import_batch",
    )


class VendorAlias(UUIDPrimaryKeyMixin, Base):
    """Workspace-scoped confirmed alias mapping to an existing canonical vendor."""

    __tablename__ = "vendor_aliases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id",
            "normalized_alias",
            name="uq_vendor_aliases_ws_normalized_alias",
        ),
        CheckConstraint(
            "char_length(btrim(alias_name)) > 0 AND char_length(btrim(normalized_alias)) > 0",
            name="nonempty_vendor_alias",
        ),
        Index("ix_vendor_aliases_ws_vendor", "workspace_id", "vendor_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    alias_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    vendor: Mapped["Vendor"] = relationship()
    created_by: Mapped["User | None"] = relationship()


class VendorResolutionCase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pending or resolved ambiguous vendor identity case for held import records."""

    __tablename__ = "vendor_resolution_cases"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "id",
            name="uq_vendor_res_cases_workspace_id_id",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_batch_id"],
            ["import_batches.workspace_id", "import_batches.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "resolved_vendor_id"],
            ["vendors.workspace_id", "vendors.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'resolved', 'rejected')",
            name="valid_vendor_resolution_status",
        ),
        CheckConstraint(
            "(status != 'resolved') OR (resolved_vendor_id IS NOT NULL)",
            name="resolved_vendor_case_requires_vendor",
        ),
        CheckConstraint(
            "(vendor_code_raw IS NOT NULL) OR (vendor_name_raw IS NOT NULL)",
            name="vendor_res_case_has_raw_identity",
        ),
        Index(
            "ix_vendor_res_cases_ws_batch_status",
            "workspace_id",
            "import_batch_id",
            "status",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    vendor_code_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    vendor_name_raw: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ambiguity_reason: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_vendor_ids_json: Mapped[list[str] | dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    status: Mapped[VendorResolutionStatus] = mapped_column(
        _str_enum(VendorResolutionStatus),
        nullable=False,
        default=VendorResolutionStatus.PENDING,
        server_default=text("'pending'"),
    )
    resolved_vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True,
        index=True,
    )
    save_alias: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    resolved_vendor: Mapped["Vendor | None"] = relationship(
        overlaps="import_batch",
    )
    resolved_by: Mapped["User | None"] = relationship()
    record_links: Mapped[list["VendorResolutionCaseRecord"]] = relationship(
        back_populates="resolution_case",
        overlaps="resolved_vendor",
    )


class VendorResolutionCaseRecord(UUIDPrimaryKeyMixin, Base):
    """Associates held ImportRecord rows with their VendorResolutionCase."""

    __tablename__ = "vendor_resolution_case_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "resolution_case_id"],
            ["vendor_resolution_cases.workspace_id", "vendor_resolution_cases.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "import_record_id"],
            ["import_records.workspace_id", "import_records.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id",
            "import_record_id",
            name="uq_vendor_res_case_records_ws_record",
        ),
        Index(
            "ix_vendor_res_case_records_ws_case",
            "workspace_id",
            "resolution_case_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    resolution_case_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    import_record_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    resolution_case: Mapped["VendorResolutionCase"] = relationship(
        back_populates="record_links",
    )
    import_record: Mapped["ImportRecord"] = relationship(
        overlaps="record_links,resolution_case",
    )
