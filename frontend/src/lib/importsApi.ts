import type {
  DecimalFormatHint,
  FinancialDocumentType,
  ImportBatchDetail,
  ImportBatchStatus,
  ImportBatchUploadResponse,
  ImportRecordStatus,
  NormalizedFilePreview,
  PaginatedImportBatchesResponse,
  PaginatedImportRecordsResponse,
  PaginatedMappingTemplatesResponse,
  PaginatedValidationIssuesResponse,
  ParsedFilePreview,
  SavedFileMapping,
  SaveFileMappingPayload,
  ValidationSeverity,
} from '../types/imports'
import { apiClient } from './apiClient'

export const IMPORT_UPLOAD_TIMEOUT_MS = 60_000
export const MAX_UPLOAD_FILE_SIZE_BYTES = 20 * 1024 * 1024
export const MAX_UPLOAD_BATCH_SIZE_BYTES = 50 * 1024 * 1024
export const MAX_UPLOAD_FILES_PER_BATCH = 10

export interface ListImportBatchesParams {
  documentType?: FinancialDocumentType | ''
  status?: ImportBatchStatus | ''
  search?: string
  limit?: number
  offset?: number
}

export const importsApi = {
  async uploadBatch(
    documentType: FinancialDocumentType,
    files: File[],
    options: { signal?: AbortSignal } = {},
  ): Promise<ImportBatchDetail> {
    const formData = new FormData()
    formData.append('document_type', documentType)
    for (const file of files) {
      formData.append('files', file, file.name)
    }
    const response = await apiClient.post<ImportBatchUploadResponse>(
      '/api/v1/imports/batches',
      formData,
      {
        timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS,
        signal: options.signal,
      },
    )
    return response.data.batch
  },

  async listBatches(
    params: ListImportBatchesParams = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedImportBatchesResponse> {
    const query = new URLSearchParams()
    if (params.documentType) {
      query.set('document_type', params.documentType)
    }
    if (params.status) {
      query.set('status', params.status)
    }
    if (params.search && params.search.trim()) {
      query.set('search', params.search.trim())
    }
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset))
    }
    const qs = query.toString()
    const response = await apiClient.get<PaginatedImportBatchesResponse>(
      `/api/v1/imports/batches${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async getBatchDetail(
    batchId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<ImportBatchDetail> {
    const response = await apiClient.get<ImportBatchDetail>(
      `/api/v1/imports/batches/${encodeURIComponent(batchId)}`,
      { signal: options.signal },
    )
    return response.data
  },

  async parseFile(
    fileId: string,
    params: {
      worksheet_name?: string | null
      header_row_number?: number | null
      delimiter?: ',' | ';' | '\t' | null
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<ParsedFilePreview> {
    const response = await apiClient.post<ParsedFilePreview>(
      `/api/v1/imports/files/${encodeURIComponent(fileId)}/parse`,
      params,
      {
        timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS,
        signal: options.signal,
      },
    )
    return response.data
  },

  async saveFileMapping(
    fileId: string,
    payload: SaveFileMappingPayload,
    options: { signal?: AbortSignal } = {},
  ): Promise<SavedFileMapping> {
    const response = await apiClient.put<SavedFileMapping>(
      `/api/v1/imports/files/${encodeURIComponent(fileId)}/mapping`,
      payload,
      { signal: options.signal },
    )
    return response.data
  },

  async listMappingTemplates(
    documentType?: FinancialDocumentType,
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedMappingTemplatesResponse> {
    const qs = documentType ? `?document_type=${encodeURIComponent(documentType)}` : ''
    const response = await apiClient.get<PaginatedMappingTemplatesResponse>(
      `/api/v1/imports/mappings${qs}`,
      { signal: options.signal },
    )
    return response.data
  },

  async normalizeFilePreview(
    fileId: string,
    params: {
      date_format?: string | null
      decimal_format?: DecimalFormatHint
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<NormalizedFilePreview> {
    const response = await apiClient.post<NormalizedFilePreview>(
      `/api/v1/imports/files/${encodeURIComponent(fileId)}/normalize-preview`,
      params,
      {
        timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS,
        signal: options.signal,
      },
    )
    return response.data
  },

  async validateBatch(
    batchId: string,
    params: {
      date_format?: string | null
      decimal_format?: DecimalFormatHint
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<ImportBatchDetail> {
    const response = await apiClient.post<ImportBatchDetail>(
      `/api/v1/imports/batches/${encodeURIComponent(batchId)}/validate`,
      params,
      {
        timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS,
        signal: options.signal,
      },
    )
    return response.data
  },

  async listBatchRecords(
    batchId: string,
    params: {
      status?: ImportRecordStatus | ''
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedImportRecordsResponse> {
    const query = new URLSearchParams()
    if (params.status) {
      query.set('status', params.status)
    }
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset))
    }
    const qs = query.toString()
    const response = await apiClient.get<PaginatedImportRecordsResponse>(
      `/api/v1/imports/batches/${encodeURIComponent(batchId)}/records${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async listBatchIssues(
    batchId: string,
    params: {
      severity?: ValidationSeverity | ''
      issue_code?: string
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedValidationIssuesResponse> {
    const query = new URLSearchParams()
    if (params.severity) {
      query.set('severity', params.severity)
    }
    if (params.issue_code) {
      query.set('issue_code', params.issue_code)
    }
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset))
    }
    const qs = query.toString()
    const response = await apiClient.get<PaginatedValidationIssuesResponse>(
      `/api/v1/imports/batches/${encodeURIComponent(batchId)}/issues${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },
}
