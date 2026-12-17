import type { FinancialDocumentType } from '../types/imports'
import type {
  ChangeSetStatus,
  CommitBatchResponse,
  DocumentChangeSetDetail,
  DocumentChangeSetSummary,
  DocumentLinkState,
  DocumentLinkStatus,
  DocumentLinkType,
  ManualLinkRequest,
  ManualUnlinkRequest,
  PaginatedDocumentChangeSetsResponse,
  PaginatedLinkHistoryResponse,
  PaginatedLinkStatesResponse,
  PaginatedTransactionsResponse,
  PaginatedVendorResolutionCasesResponse,
  PaginatedVendorsResponse,
  ResolveChangeSetRequest,
  ResolveVendorCaseRequest,
  TransactionDetail,
  VendorAlias,
  VendorDetail,
  VendorResolutionCaseDetail,
  VendorResolutionCaseSummary,
  VendorResolutionStatus,
} from '../types/transactions'
import { IMPORT_UPLOAD_TIMEOUT_MS } from './importsApi'
import { apiClient } from './apiClient'

export interface ListTransactionsParams {
  documentType?: FinancialDocumentType | ''
  vendorId?: string
  search?: string
  status?: string
  dateFrom?: string
  dateTo?: string
  limit?: number
  offset?: number
}

export const transactionsApi = {
  async commitImportBatch(
    batchId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<CommitBatchResponse> {
    const response = await apiClient.post<CommitBatchResponse>(
      `/api/v1/imports/batches/${encodeURIComponent(batchId)}/commit`,
      undefined,
      {
        timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS,
        signal: options.signal,
      },
    )
    return response.data
  },

  async listTransactions(
    params: ListTransactionsParams = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedTransactionsResponse> {
    const query = new URLSearchParams()
    if (params.documentType) query.set('document_type', params.documentType)
    if (params.vendorId) query.set('vendor_id', params.vendorId)
    if (params.search?.trim()) query.set('search', params.search.trim())
    if (params.status?.trim()) query.set('status', params.status.trim())
    if (params.dateFrom) query.set('date_from', params.dateFrom)
    if (params.dateTo) query.set('date_to', params.dateTo)
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedTransactionsResponse>(
      `/api/v1/transactions${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async getTransactionDetail(
    documentType: FinancialDocumentType,
    documentId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<TransactionDetail> {
    const response = await apiClient.get<TransactionDetail>(
      `/api/v1/transactions/${documentType}/${documentId}`,
      { signal: options.signal },
    )
    return response.data
  },

  async listLinkStates(
    params: {
      status?: DocumentLinkStatus | ''
      linkType?: DocumentLinkType | ''
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedLinkStatesResponse> {
    const query = new URLSearchParams()
    if (params.status) query.set('status', params.status)
    if (params.linkType) query.set('link_type', params.linkType)
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedLinkStatesResponse>(
      `/api/v1/transactions/links/states${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async listLinkHistory(
    params: {
      linkType?: DocumentLinkType | ''
      sourceDocumentId?: string
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedLinkHistoryResponse> {
    const query = new URLSearchParams()
    if (params.linkType) query.set('link_type', params.linkType)
    if (params.sourceDocumentId) query.set('source_document_id', params.sourceDocumentId)
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedLinkHistoryResponse>(
      `/api/v1/transactions/links/history${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async manualLink(
    payload: ManualLinkRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<DocumentLinkState> {
    const response = await apiClient.post<DocumentLinkState>(
      '/api/v1/transactions/links/manual',
      payload,
      { signal: options.signal },
    )
    return response.data
  },

  async manualUnlink(
    payload: ManualUnlinkRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<DocumentLinkState> {
    const response = await apiClient.post<DocumentLinkState>(
      '/api/v1/transactions/links/unlink',
      payload,
      { signal: options.signal },
    )
    return response.data
  },

  async listChangeSets(
    params: {
      batchId?: string
      status?: ChangeSetStatus | ''
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedDocumentChangeSetsResponse> {
    const query = new URLSearchParams()
    if (params.batchId) query.set('batch_id', params.batchId)
    if (params.status) query.set('status', params.status)
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedDocumentChangeSetsResponse>(
      `/api/v1/transactions/change-sets${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async getChangeSetDetail(
    changeSetId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<DocumentChangeSetDetail> {
    const response = await apiClient.get<DocumentChangeSetDetail>(
      `/api/v1/transactions/change-sets/${changeSetId}`,
      { signal: options.signal },
    )
    return response.data
  },

  async resolveChangeSet(
    changeSetId: string,
    payload: ResolveChangeSetRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<DocumentChangeSetSummary> {
    const response = await apiClient.post<DocumentChangeSetSummary>(
      `/api/v1/transactions/change-sets/${changeSetId}/resolve`,
      payload,
      { signal: options.signal },
    )
    return response.data
  },

  async listVendorResolutions(
    params: {
      batchId?: string
      status?: VendorResolutionStatus | ''
      limit?: number
      offset?: number
    } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedVendorResolutionCasesResponse> {
    const query = new URLSearchParams()
    if (params.batchId) query.set('batch_id', params.batchId)
    if (params.status) query.set('status', params.status)
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedVendorResolutionCasesResponse>(
      `/api/v1/transactions/vendor-resolutions${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async getVendorResolutionDetail(
    caseId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<VendorResolutionCaseDetail> {
    const response = await apiClient.get<VendorResolutionCaseDetail>(
      `/api/v1/transactions/vendor-resolutions/${caseId}`,
      { signal: options.signal },
    )
    return response.data
  },

  async resolveVendorCase(
    caseId: string,
    payload: ResolveVendorCaseRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<VendorResolutionCaseSummary> {
    const response = await apiClient.post<VendorResolutionCaseSummary>(
      `/api/v1/transactions/vendor-resolutions/${caseId}/resolve`,
      payload,
      { signal: options.signal },
    )
    return response.data
  },

  async listVendors(
    params: { search?: string; limit?: number; offset?: number } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<PaginatedVendorsResponse> {
    const query = new URLSearchParams()
    if (params.search?.trim()) query.set('search', params.search.trim())
    if (params.limit !== undefined) query.set('limit', String(params.limit))
    if (params.offset !== undefined) query.set('offset', String(params.offset))
    const qs = query.toString()
    const response = await apiClient.get<PaginatedVendorsResponse>(
      `/api/v1/transactions/vendors${qs ? `?${qs}` : ''}`,
      { signal: options.signal },
    )
    return response.data
  },

  async getVendorDetail(
    vendorId: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<VendorDetail> {
    const response = await apiClient.get<VendorDetail>(
      `/api/v1/transactions/vendors/${vendorId}`,
      { signal: options.signal },
    )
    return response.data
  },

  async createVendorAlias(
    vendorId: string,
    aliasName: string,
    options: { signal?: AbortSignal } = {},
  ): Promise<VendorAlias> {
    const response = await apiClient.post<VendorAlias>(
      `/api/v1/transactions/vendors/${vendorId}/aliases`,
      { alias_name: aliasName },
      { signal: options.signal },
    )
    return response.data
  },
}
