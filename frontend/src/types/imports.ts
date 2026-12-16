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
  column_mapping_id: string | null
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

export type HeaderConfidence = 'high' | 'medium' | 'low' | 'none'
export type MatchMethod =
  | 'exact'
  | 'case_insensitive'
  | 'normalized_alias'
  | 'token_overlap'
  | 'ambiguous'
  | 'unmapped'

export interface CanonicalFieldSpec {
  name: string
  label: string
  level: 'header' | 'line'
  required_mode: 'always' | 'when_line_mapped' | 'optional'
  expected_type: 'string' | 'decimal' | 'date' | 'integer'
  description: string
}

export interface ParsedWorksheet {
  name: string
  index: number
  is_hidden: boolean
  is_empty: boolean
}

export interface ParsedColumn {
  position: number
  raw_name: string
  display_name: string
  is_blank_header: boolean
  is_duplicate_header: boolean
  sample_values: Array<string | null>
}

export interface ParsedRow {
  source_row_number: number
  cells: Record<string, string | null>
  raw_values: Array<string | null>
  has_column_mismatch: boolean
}

export interface ParserWarning {
  code: string
  message: string
  source_row_number: number | null
}

export interface HeaderDetection {
  selected_row_number: number | null
  confidence: HeaderConfidence
  reason: string
  candidate_rows: number[]
}

export interface ColumnMappingSuggestion {
  source_column: string
  position: number
  suggested_canonical_field: string | null
  confidence: number
  match_method: MatchMethod
  requires_confirmation: boolean
  candidate_fields: string[]
}

export interface MappingTemplateSummary {
  id: string
  workspace_id: string
  document_type: FinancialDocumentType
  name: string
  is_default: boolean
  header_row_number: number
  worksheet_name: string | null
  delimiter: string | null
  field_mappings: Record<string, string>
  source_columns_signature: string[]
  created_at: string
  updated_at: string
}

export interface MatchingTemplateCandidate {
  template: MappingTemplateSummary
  similarity_score: number
  matched_source_columns: number
  total_template_columns: number
  is_exact_structure_match: boolean
}

export interface SavedFileMapping {
  id: string
  file_id: string
  document_type: FinancialDocumentType
  is_template: boolean
  template_name: string | null
  is_default: boolean
  worksheet_name: string | null
  header_row_number: number
  delimiter: string | null
  field_mappings: Record<string, string>
  unmapped_columns: string[]
  updated_at: string
}

export interface ParsedFilePreview {
  file_id: string
  import_batch_id: string
  original_filename: string
  document_type: FinancialDocumentType
  format: 'csv' | 'xlsx'
  encoding: string | null
  delimiter: string | null
  worksheets: ParsedWorksheet[]
  selected_worksheet: string | null
  header_detection: HeaderDetection
  columns: ParsedColumn[]
  preview_rows: ParsedRow[]
  total_data_rows: number
  empty_row_count: number
  warnings: ParserWarning[]
  canonical_fields: CanonicalFieldSpec[]
  suggestions: ColumnMappingSuggestion[]
  matching_templates: MatchingTemplateCandidate[]
  saved_mapping: SavedFileMapping | null
}

export interface SaveFileMappingPayload {
  column_mapping_id?: string | null
  save_as_template_name?: string | null
  is_default?: boolean
  worksheet_name?: string | null
  header_row_number: number
  delimiter?: ',' | ';' | '\t' | null
  field_mappings: Record<string, string>
}

export interface PaginatedMappingTemplatesResponse {
  items: MappingTemplateSummary[]
  total: number
  limit: number
  offset: number
}

export type DecimalFormatHint = 'auto' | 'dot_decimal' | 'comma_decimal'
export type NormalizationStatus = 'normalized' | 'empty' | 'error' | 'ambiguous'

export interface NormalizedFieldPreview {
  canonical_field: string
  source_column: string | null
  raw_value: string | null
  normalized_value: string | number | null
  status: NormalizationStatus
  error_code: string | null
  error_message: string | null
  applied_rule: string | null
}

export interface NormalizedRowPreview {
  source_row_number: number
  row_hash: string
  status: 'normalized' | 'failed'
  fields: NormalizedFieldPreview[]
  unmapped_raw: Record<string, string | null>
  issue_count: number
}

export interface NormalizedFilePreview {
  file_id: string
  import_batch_id: string
  document_type: FinancialDocumentType
  date_format: string | null
  decimal_format: DecimalFormatHint
  total_preview_rows: number
  normalized_row_count: number
  failed_row_count: number
  field_issue_count: number
  mapped_fields: string[]
  rows: NormalizedRowPreview[]
}

export type ImportRecordStatus =
  | 'pending'
  | 'valid'
  | 'invalid'
  | 'persisted'
  | 'duplicate_skipped'
  | 'conflict_pending'
  | 'superseded'

export type ValidationSeverity = 'error' | 'warning'

export interface ValidationIssueItem {
  id: string
  import_batch_id: string
  import_record_id: string | null
  severity: ValidationSeverity
  issue_code: string
  field_name: string | null
  message: string
  raw_value: string | null
  created_at: string
}

export interface ImportRecordItem {
  id: string
  import_batch_id: string
  import_file_id: string
  row_number: number
  row_hash: string
  status: ImportRecordStatus
  conflict_reason: string | null
  raw_payload: Record<string, string | null>
  normalized_payload: Record<string, unknown> | null
  validation_issues: ValidationIssueItem[]
  created_at: string
}

export interface PaginatedImportRecordsResponse {
  items: ImportRecordItem[]
  total: number
  limit: number
  offset: number
}

export interface PaginatedValidationIssuesResponse {
  items: ValidationIssueItem[]
  total: number
  limit: number
  offset: number
}
