import type {
  FinancialDocumentType,
  ImportBatchStatus,
  ImportRecordStatus,
} from './imports'

export type InvoiceSubtype = 'standard_invoice' | 'credit_note'
export type FinancialDirection = 'debit' | 'credit'
export type DocumentChangeType = 'created' | 'line_added' | 'confirmed_update'

export type DocumentLinkType =
  | 'gr_to_po'
  | 'invoice_to_po'
  | 'invoice_to_gr'
  | 'payment_to_invoice'

export type DocumentLinkStatus =
  | 'unmatched'
  | 'ambiguous'
  | 'matched'
  | 'manually_linked'
  | 'not_applicable'

export type DocumentLinkSource = 'auto' | 'manual'
export type DocumentLinkMethod = 'exact_ref' | 'back_link' | 'manual' | 'unlink' | 'relink'
export type ChangeSetStatus = 'pending' | 'accepted' | 'rejected'
export type VendorResolutionStatus = 'pending' | 'resolved' | 'rejected'

export interface CommitBatchResponse {
  batch_id: string
  status: ImportBatchStatus
  total_rows: number
  persisted_rows: number
  skipped_rows: number
  conflict_rows: number
  invalid_rows: number
  documents_created: number
  lines_added: number
  change_sets_created: number
  vendor_cases_created: number
  group_errors: string[]
}

export interface VendorSummary {
  id: string
  workspace_id: string
  vendor_code: string | null
  canonical_name: string
  normalized_name: string
  tax_id: string | null
  is_active: boolean
  created_at: string
}

export interface PaginatedVendorsResponse {
  items: VendorSummary[]
  total: number
  limit: number
  offset: number
}

export interface VendorAlias {
  id: string
  vendor_id: string
  alias_name: string
  normalized_alias: string
  created_by_user_id: string | null
  created_at: string
}

export interface VendorDetail extends VendorSummary {
  aliases: VendorAlias[]
}

export interface TransactionSummary {
  id: string
  workspace_id: string
  document_type: FinancialDocumentType
  document_number: string
  vendor_id: string
  vendor_name: string
  vendor_code: string | null
  currency: string | null
  amount: string | null
  document_date: string
  status: string
  revision_number: number
  document_subtype: InvoiceSubtype | null
  financial_direction: FinancialDirection | null
  reference_po: string | null
  reference_gr: string | null
  reference_invoice: string | null
  created_at: string
}

export interface PaginatedTransactionsResponse {
  items: TransactionSummary[]
  total: number
  limit: number
  offset: number
}

export interface TransactionLine {
  id: string
  line_number: number
  item_reference: string | null
  description: string | null
  quantity: string | null
  unit_of_measure: string | null
  unit_price: string | null
  tax_amount: string | null
  line_total: string | null
  po_line_number_ref: number | null
  purchase_order_line_id: string | null
  receipt_date: string | null
}

export interface TransactionRevision {
  id: string
  revision_number: number
  change_type: DocumentChangeType
  import_batch_id: string
  import_record_id: string
  confirmed_by_user_id: string | null
  confirmed_at: string | null
  created_at: string
}

export interface TransactionProvenance {
  import_record_id: string
  import_batch_id: string
  import_file_id: string
  original_filename: string
  row_number: number
  status: ImportRecordStatus
}

export interface DocumentLinkState {
  id: string
  workspace_id: string
  link_type: DocumentLinkType
  goods_receipt_id: string | null
  invoice_id: string | null
  payment_id: string | null
  target_purchase_order_id: string | null
  target_goods_receipt_id: string | null
  target_invoice_id: string | null
  external_reference: string | null
  status: DocumentLinkStatus
  candidate_ids: string[]
  mismatch_reason: string | null
  resolved_by_user_id: string | null
  resolved_at: string | null
  updated_at: string
}

export interface PaginatedLinkStatesResponse {
  items: DocumentLinkState[]
  total: number
  limit: number
  offset: number
}

export interface DocumentLinkHistory {
  id: string
  workspace_id: string
  link_type: DocumentLinkType
  goods_receipt_id: string | null
  invoice_id: string | null
  payment_id: string | null
  target_purchase_order_id: string | null
  target_goods_receipt_id: string | null
  target_invoice_id: string | null
  original_reference: string | null
  previous_status: DocumentLinkStatus | null
  new_status: DocumentLinkStatus
  matching_method: DocumentLinkMethod
  candidates: string[]
  reason: string | null
  actor_user_id: string | null
  created_at: string
}

export interface PaginatedLinkHistoryResponse {
  items: DocumentLinkHistory[]
  total: number
  limit: number
  offset: number
}

export interface InvoiceGrLinkItem {
  id: string
  invoice_id: string
  goods_receipt_id: string
  link_source: DocumentLinkSource
  linked_by_user_id: string | null
  linked_at: string
  notes: string | null
}

export interface TransactionDetail {
  document: TransactionSummary
  header_details: Record<string, unknown>
  lines: TransactionLine[]
  link_states: DocumentLinkState[]
  invoice_gr_links: InvoiceGrLinkItem[]
  link_history: DocumentLinkHistory[]
  revisions: TransactionRevision[]
  provenance: TransactionProvenance[]
}

export interface HeldImportRecordSummary {
  id: string
  import_file_id: string
  row_number: number
  status: ImportRecordStatus
  normalized_payload: Record<string, unknown> | null
}

export interface VendorResolutionCaseSummary {
  id: string
  workspace_id: string
  import_batch_id: string
  vendor_code_raw: string | null
  vendor_name_raw: string | null
  ambiguity_reason: string
  candidate_vendor_ids: string[]
  status: VendorResolutionStatus
  resolved_vendor_id: string | null
  save_alias: boolean
  resolved_by_user_id: string | null
  resolved_at: string | null
  resolution_reason: string | null
  created_at: string
}

export interface PaginatedVendorResolutionCasesResponse {
  items: VendorResolutionCaseSummary[]
  total: number
  limit: number
  offset: number
}

export interface VendorResolutionCaseDetail extends VendorResolutionCaseSummary {
  candidate_vendors: VendorSummary[]
  held_records: HeldImportRecordSummary[]
}

export interface ResolveVendorCaseRequest {
  action: 'select_existing' | 'create_new' | 'reject'
  vendor_id?: string | null
  canonical_name?: string | null
  vendor_code?: string | null
  save_alias?: boolean
  reason: string
}

export interface DocumentChangeSetSummary {
  id: string
  workspace_id: string
  import_batch_id: string
  document_type: FinancialDocumentType
  purchase_order_id: string | null
  goods_receipt_id: string | null
  invoice_id: string | null
  payment_id: string | null
  base_revision_number: number
  status: ChangeSetStatus
  diff_summary_json: {
    header_changes?: Record<string, { old: unknown; new: unknown }>
    added_lines?: Array<Record<string, unknown>>
    modified_lines?: Array<{
      line_number: number
      old: Record<string, unknown>
      new: Record<string, unknown>
    }>
  }
  resolved_by_user_id: string | null
  resolved_at: string | null
  resolution_reason: string | null
  created_at: string
}

export interface PaginatedDocumentChangeSetsResponse {
  items: DocumentChangeSetSummary[]
  total: number
  limit: number
  offset: number
}

export interface DocumentChangeSetDetail extends DocumentChangeSetSummary {
  original_snapshot_json: Record<string, unknown>
  proposed_snapshot_json: Record<string, unknown>
  contributing_records: HeldImportRecordSummary[]
}

export interface ResolveChangeSetRequest {
  action: 'accept' | 'reject'
  reason: string
}

export interface ManualLinkRequest {
  link_type: DocumentLinkType
  source_document_id: string
  target_document_id: string
  reason: string
}

export interface ManualUnlinkRequest {
  link_type: DocumentLinkType
  source_document_id: string
  target_document_id?: string | null
  reason: string
}
