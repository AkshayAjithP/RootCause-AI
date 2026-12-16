"""Canonical financial field registry grounded in WP-01 SQLAlchemy models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import BadRequestException
from app.models.financial_enums import FinancialDocumentType

FieldLevel = Literal["header", "line"]
RequiredMode = Literal["always", "when_line_mapped", "optional"]
ExpectedRawType = Literal["string", "decimal", "date", "integer"]


@dataclass(frozen=True)
class CanonicalFieldSpec:
    """Definition of one canonical target field for a financial document type."""

    name: str
    label: str
    level: FieldLevel
    required_mode: RequiredMode
    expected_type: ExpectedRawType
    description: str
    aliases: tuple[str, ...] = ()


CANONICAL_FIELDS_BY_DOC_TYPE: dict[FinancialDocumentType, tuple[CanonicalFieldSpec, ...]] = {
    FinancialDocumentType.PURCHASE_ORDER: (
        CanonicalFieldSpec(
            name="po_number",
            label="PO Number",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Purchase Order identifier (String 128).",
            aliases=("po_no", "po_num", "purchase_order_no", "purchase_order_number", "order_no", "order_number"),
        ),
        CanonicalFieldSpec(
            name="vendor_name_raw",
            label="Vendor Name",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Supplier/vendor display name (String 255).",
            aliases=("vendor_name", "vendor", "supplier", "supplier_name", "payee"),
        ),
        CanonicalFieldSpec(
            name="vendor_code_raw",
            label="Vendor Code",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="External ERP vendor code (String 128).",
            aliases=("vendor_code", "vendor_id", "supplier_code", "supplier_id"),
        ),
        CanonicalFieldSpec(
            name="currency",
            label="Currency",
            level="header",
            required_mode="always",
            expected_type="string",
            description="3-letter ISO currency code.",
            aliases=("curr", "ccy", "currency_code"),
        ),
        CanonicalFieldSpec(
            name="total_amount",
            label="Total Amount",
            level="header",
            required_mode="always",
            expected_type="decimal",
            description="PO gross total amount (Numeric 18,4).",
            aliases=("po_total", "order_total", "gross_amount", "amount", "total"),
        ),
        CanonicalFieldSpec(
            name="tax_amount",
            label="Header Tax Amount",
            level="header",
            required_mode="optional",
            expected_type="decimal",
            description="PO header tax amount (Numeric 18,4).",
            aliases=("header_tax", "tax", "vat_amount", "gst_amount"),
        ),
        CanonicalFieldSpec(
            name="order_date",
            label="Order Date",
            level="header",
            required_mode="always",
            expected_type="date",
            description="Purchase order issue date.",
            aliases=("po_date", "created_date", "issue_date"),
        ),
        CanonicalFieldSpec(
            name="expected_delivery_date",
            label="Expected Delivery Date",
            level="header",
            required_mode="optional",
            expected_type="date",
            description="Expected delivery date.",
            aliases=("delivery_date", "eta", "expected_date"),
        ),
        CanonicalFieldSpec(
            name="status",
            label="Status",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="PO status (defaults to 'open').",
            aliases=("po_status", "document_status"),
        ),
        CanonicalFieldSpec(
            name="line_number",
            label="Line Number",
            level="line",
            required_mode="optional",
            expected_type="integer",
            description="1-based line item sequence number.",
            aliases=("line_no", "line_num", "item_no"),
        ),
        CanonicalFieldSpec(
            name="item_reference",
            label="Item Reference / SKU",
            level="line",
            required_mode="optional",
            expected_type="string",
            description="Item or SKU reference (String 128).",
            aliases=("item_code", "sku", "part_number", "item_ref"),
        ),
        CanonicalFieldSpec(
            name="description",
            label="Line Description",
            level="line",
            required_mode="when_line_mapped",
            expected_type="string",
            description="Line item description (String 500).",
            aliases=("item_description", "line_desc", "line_description"),
        ),
        CanonicalFieldSpec(
            name="quantity",
            label="Quantity",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Ordered line quantity (Numeric 18,4).",
            aliases=("qty", "ordered_qty", "order_qty"),
        ),
        CanonicalFieldSpec(
            name="unit_of_measure",
            label="Unit of Measure",
            level="line",
            required_mode="optional",
            expected_type="string",
            description="Unit of measure (String 32).",
            aliases=("uom", "unit"),
        ),
        CanonicalFieldSpec(
            name="unit_price",
            label="Unit Price",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Line unit price (Numeric 18,4).",
            aliases=("price", "rate", "unit_cost"),
        ),
        CanonicalFieldSpec(
            name="line_tax_amount",
            label="Line Tax Amount",
            level="line",
            required_mode="optional",
            expected_type="decimal",
            description="Line-level tax amount (Numeric 18,4).",
            aliases=("line_tax",),
        ),
        CanonicalFieldSpec(
            name="line_total",
            label="Line Total",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Line extended total (Numeric 18,4).",
            aliases=("line_amount", "extended_price", "extended_amount"),
        ),
    ),
    FinancialDocumentType.GOODS_RECEIPT: (
        CanonicalFieldSpec(
            name="gr_number",
            label="Goods Receipt Number",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Goods Receipt identifier (String 128).",
            aliases=("gr_no", "grn", "receipt_no", "receipt_number"),
        ),
        CanonicalFieldSpec(
            name="po_number_ref",
            label="PO Number Reference",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Referenced Purchase Order number.",
            aliases=("po_number", "po_no", "po_ref", "purchase_order_no"),
        ),
        CanonicalFieldSpec(
            name="vendor_name_raw",
            label="Vendor Name",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Supplier/vendor display name (String 255).",
            aliases=("vendor_name", "vendor", "supplier", "supplier_name"),
        ),
        CanonicalFieldSpec(
            name="vendor_code_raw",
            label="Vendor Code",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="External ERP vendor code (String 128).",
            aliases=("vendor_code", "vendor_id", "supplier_code", "supplier_id"),
        ),
        CanonicalFieldSpec(
            name="receipt_date",
            label="Receipt Date",
            level="header",
            required_mode="always",
            expected_type="date",
            description="Goods receipt date.",
            aliases=("gr_date", "received_date", "delivery_date"),
        ),
        CanonicalFieldSpec(
            name="status",
            label="Status",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="GR status (defaults to 'received').",
            aliases=("gr_status", "document_status"),
        ),
        CanonicalFieldSpec(
            name="line_number",
            label="Line Number",
            level="line",
            required_mode="optional",
            expected_type="integer",
            description="1-based receipt line number.",
            aliases=("line_no", "line_num"),
        ),
        CanonicalFieldSpec(
            name="po_line_number_ref",
            label="PO Line Number Reference",
            level="line",
            required_mode="optional",
            expected_type="integer",
            description="Referenced PO line number.",
            aliases=("po_line_no", "po_line_number"),
        ),
        CanonicalFieldSpec(
            name="item_reference",
            label="Item Reference / SKU",
            level="line",
            required_mode="optional",
            expected_type="string",
            description="Item or SKU reference (String 128).",
            aliases=("item_code", "sku", "item_ref"),
        ),
        CanonicalFieldSpec(
            name="received_quantity",
            label="Received Quantity",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Quantity received (Numeric 18,4).",
            aliases=("received_qty", "qty_received", "quantity", "qty"),
        ),
        CanonicalFieldSpec(
            name="unit_of_measure",
            label="Unit of Measure",
            level="line",
            required_mode="optional",
            expected_type="string",
            description="Unit of measure (String 32).",
            aliases=("uom", "unit"),
        ),
    ),
    FinancialDocumentType.INVOICE: (
        CanonicalFieldSpec(
            name="invoice_number",
            label="Invoice / Credit Note Number",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Invoice or credit note number (String 128).",
            aliases=("invoice_no", "inv_no", "inv_number", "bill_no", "doc_no"),
        ),
        CanonicalFieldSpec(
            name="document_subtype",
            label="Document Subtype",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="'standard_invoice' or 'credit_note' (defaults to 'standard_invoice').",
            aliases=("invoice_type", "subtype", "doc_subtype"),
        ),
        CanonicalFieldSpec(
            name="po_number_ref",
            label="PO Number Reference",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Referenced Purchase Order number.",
            aliases=("po_number", "po_no", "po_ref"),
        ),
        CanonicalFieldSpec(
            name="gr_number_ref",
            label="GR Number Reference",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Referenced Goods Receipt number.",
            aliases=("gr_number", "gr_no", "grn", "receipt_no"),
        ),
        CanonicalFieldSpec(
            name="vendor_name_raw",
            label="Vendor Name",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Supplier/vendor display name (String 255).",
            aliases=("vendor_name", "vendor", "supplier_name", "supplier"),
        ),
        CanonicalFieldSpec(
            name="vendor_code_raw",
            label="Vendor Code",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="External ERP vendor code (String 128).",
            aliases=("vendor_code", "vendor_id", "supplier_code", "supplier_id"),
        ),
        CanonicalFieldSpec(
            name="currency",
            label="Currency",
            level="header",
            required_mode="always",
            expected_type="string",
            description="3-letter ISO currency code.",
            aliases=("curr", "ccy", "currency_code"),
        ),
        CanonicalFieldSpec(
            name="subtotal_amount",
            label="Subtotal Amount",
            level="header",
            required_mode="optional",
            expected_type="decimal",
            description="Pre-tax invoice subtotal (Numeric 18,4).",
            aliases=("subtotal", "net_amount", "sub_total"),
        ),
        CanonicalFieldSpec(
            name="tax_amount",
            label="Tax Amount",
            level="header",
            required_mode="optional",
            expected_type="decimal",
            description="Invoice header tax amount (Numeric 18,4).",
            aliases=("tax", "vat", "gst", "vat_amount"),
        ),
        CanonicalFieldSpec(
            name="total_amount",
            label="Total Amount",
            level="header",
            required_mode="always",
            expected_type="decimal",
            description="Gross invoice total (Numeric 18,4).",
            aliases=("invoice_amount", "gross_amount", "amount", "total"),
        ),
        CanonicalFieldSpec(
            name="invoice_date",
            label="Invoice Date",
            level="header",
            required_mode="always",
            expected_type="date",
            description="Invoice issue date.",
            aliases=("inv_date", "bill_date", "doc_date"),
        ),
        CanonicalFieldSpec(
            name="due_date",
            label="Due Date",
            level="header",
            required_mode="optional",
            expected_type="date",
            description="Payment due date.",
            aliases=("payment_due_date", "maturity_date"),
        ),
        CanonicalFieldSpec(
            name="status",
            label="Status",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Invoice status (defaults to 'open').",
            aliases=("invoice_status", "document_status"),
        ),
        CanonicalFieldSpec(
            name="line_number",
            label="Line Number",
            level="line",
            required_mode="optional",
            expected_type="integer",
            description="1-based invoice line number.",
            aliases=("line_no", "line_num"),
        ),
        CanonicalFieldSpec(
            name="po_line_number_ref",
            label="PO Line Number Reference",
            level="line",
            required_mode="optional",
            expected_type="integer",
            description="Referenced PO line number.",
            aliases=("po_line_no", "po_line_number"),
        ),
        CanonicalFieldSpec(
            name="description",
            label="Line Description",
            level="line",
            required_mode="when_line_mapped",
            expected_type="string",
            description="Line item description (String 500).",
            aliases=("line_desc", "item_description", "line_description"),
        ),
        CanonicalFieldSpec(
            name="quantity",
            label="Quantity",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Billed line quantity (Numeric 18,4).",
            aliases=("qty", "billed_qty", "invoiced_qty"),
        ),
        CanonicalFieldSpec(
            name="unit_price",
            label="Unit Price",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Line unit price (Numeric 18,4).",
            aliases=("price", "rate"),
        ),
        CanonicalFieldSpec(
            name="line_tax_amount",
            label="Line Tax Amount",
            level="line",
            required_mode="optional",
            expected_type="decimal",
            description="Line-level tax amount (Numeric 18,4).",
            aliases=("line_tax",),
        ),
        CanonicalFieldSpec(
            name="line_total",
            label="Line Total",
            level="line",
            required_mode="when_line_mapped",
            expected_type="decimal",
            description="Line extended total (Numeric 18,4).",
            aliases=("line_amount", "extended_amount", "extended_price"),
        ),
    ),
    FinancialDocumentType.PAYMENT: (
        CanonicalFieldSpec(
            name="payment_reference",
            label="Payment Reference",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Unique payment/UTR/cheque reference (String 128).",
            aliases=("payment_ref", "utr", "check_no", "cheque_no", "txn_id", "transaction_id"),
        ),
        CanonicalFieldSpec(
            name="invoice_number_ref",
            label="Invoice Number Reference",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Referenced invoice number.",
            aliases=("invoice_no", "invoice_number", "inv_no", "inv_ref"),
        ),
        CanonicalFieldSpec(
            name="vendor_name_raw",
            label="Vendor Name",
            level="header",
            required_mode="always",
            expected_type="string",
            description="Payee/vendor display name (String 255).",
            aliases=("vendor_name", "vendor", "payee", "supplier_name", "supplier"),
        ),
        CanonicalFieldSpec(
            name="vendor_code_raw",
            label="Vendor Code",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="External ERP vendor code (String 128).",
            aliases=("vendor_code", "vendor_id", "supplier_code", "supplier_id"),
        ),
        CanonicalFieldSpec(
            name="currency",
            label="Currency",
            level="header",
            required_mode="always",
            expected_type="string",
            description="3-letter ISO currency code.",
            aliases=("curr", "ccy", "currency_code"),
        ),
        CanonicalFieldSpec(
            name="amount",
            label="Payment Amount",
            level="header",
            required_mode="always",
            expected_type="decimal",
            description="Payment amount (Numeric 18,4).",
            aliases=("paid_amount", "payment_amount", "total_amount"),
        ),
        CanonicalFieldSpec(
            name="payment_date",
            label="Payment Date",
            level="header",
            required_mode="always",
            expected_type="date",
            description="Payment posting/value date.",
            aliases=("paid_date", "value_date", "settlement_date"),
        ),
        CanonicalFieldSpec(
            name="payment_method",
            label="Payment Method",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Payment channel/method (String 64).",
            aliases=("method", "mode", "channel"),
        ),
        CanonicalFieldSpec(
            name="status",
            label="Status",
            level="header",
            required_mode="optional",
            expected_type="string",
            description="Payment status (defaults to 'posted').",
            aliases=("payment_status", "document_status"),
        ),
    ),
}


def get_canonical_fields(document_type: FinancialDocumentType) -> tuple[CanonicalFieldSpec, ...]:
    """Return canonical field specifications for a financial document type."""
    return CANONICAL_FIELDS_BY_DOC_TYPE[document_type]


def validate_field_mappings(
    document_type: FinancialDocumentType,
    field_mappings: dict[str, str],
    available_source_columns: set[str],
) -> None:
    """Validate canonical targets, source column existence, and header/line requirements."""
    specs = {spec.name: spec for spec in get_canonical_fields(document_type)}

    seen_sources: dict[str, str] = {}
    for canonical_name, source_col in field_mappings.items():
        if canonical_name not in specs:
            raise BadRequestException(
                f"Unknown canonical field '{canonical_name}' for {document_type.value}.",
                code="INVALID_CANONICAL_FIELD",
            )
        if source_col not in available_source_columns:
            raise BadRequestException(
                f"Source column '{source_col}' does not exist in the selected header row.",
                code="UNKNOWN_SOURCE_COLUMN",
            )
        if source_col in seen_sources:
            raise BadRequestException(
                f"Source column '{source_col}' cannot be mapped to multiple canonical fields.",
                code="DUPLICATE_SOURCE_MAPPING",
            )
        seen_sources[source_col] = canonical_name

    mapped_fields = set(field_mappings.keys())
    missing_header = [
        spec.name
        for spec in specs.values()
        if spec.required_mode == "always" and spec.name not in mapped_fields
    ]
    if missing_header:
        raise BadRequestException(
            f"Missing required header field mappings: {', '.join(missing_header)}.",
            code="MISSING_REQUIRED_MAPPINGS",
        )

    any_line_mapped = any(specs[name].level == "line" for name in mapped_fields)
    if any_line_mapped:
        missing_line = [
            spec.name
            for spec in specs.values()
            if spec.required_mode == "when_line_mapped" and spec.name not in mapped_fields
        ]
        if missing_line:
            raise BadRequestException(
                f"Line-level mapping requires: {', '.join(missing_line)}.",
                code="MISSING_REQUIRED_LINE_MAPPINGS",
            )
