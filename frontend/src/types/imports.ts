export type FinancialDocumentType =
  | 'purchase_order'
  | 'goods_receipt'
  | 'invoice'
  | 'payment'

export type ImportBatchStatus =
  | 'pending'
  | 'validating'
  | 'validated'
  | 'importing'
  | 'completed'
  | 'completed_with_errors'
  | 'failed'

export interface UploaderSummary {
  id: string
  username: string
  full_name: string
}

export interface DuplicateFileWarning {
  is_duplicate: boolean
  previous_import_file_id: string
  previous_import_batch_id: string
  previous_uploaded_at: string
  previous_filename: string
  message: string
}

export interface ImportFileItem {
  id: string
  original_filename: string
  content_type: string
  file_size_bytes: number
  file_hash: string
  duplicate_warning: DuplicateFileWarning | null
  created_at: string
}

export interface ImportBatchSummary {
  id: string
  workspace_id: string
  document_type: FinancialDocumentType
  status: ImportBatchStatus
  uploaded_by: UploaderSummary
  file_count: number
  primary_filename: string | null
  filenames: string[]
  total_size_bytes: number
  total_rows: number
  valid_rows: number
  invalid_rows: number
  persisted_rows: number
  skipped_rows: number
  conflict_rows: number
  has_duplicate_files: boolean
  created_at: string
  started_at: string | null
  completed_at: string | null
  error_summary: string | null
}

export interface ImportBatchDetail extends ImportBatchSummary {
  correlation_id: string | null
  files: ImportFileItem[]
}

export interface ImportBatchUploadResponse {
  batch: ImportBatchDetail
}

export interface PaginatedImportBatchesResponse {
  items: ImportBatchSummary[]
  total: number
  limit: number
  offset: number
}
