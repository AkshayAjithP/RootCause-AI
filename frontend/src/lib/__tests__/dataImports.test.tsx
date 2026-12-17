import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DataImportsPage } from '../../pages/DataImportsPage'
import type { ImportBatchDetail, PaginatedImportBatchesResponse } from '../../types/imports'
import { apiClient, setApiAuthHandlers } from '../apiClient'
import { IMPORT_UPLOAD_TIMEOUT_MS, importsApi } from '../importsApi'
import { transactionsApi } from '../transactionsApi'

const mockUseAuth = vi.fn()

vi.mock('../../hooks/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}))

function makeBatchDetail(overrides: Partial<ImportBatchDetail> = {}): ImportBatchDetail {
  return {
    id: 'batch-1111',
    workspace_id: 'ws-1',
    document_type: 'invoice',
    status: 'pending',
    uploaded_by: {
      id: 'user-1',
      username: 'analyst1',
      full_name: 'Alex Analyst',
    },
    file_count: 1,
    primary_filename: 'invoices_jan.csv',
    filenames: ['invoices_jan.csv'],
    total_size_bytes: 128,
    total_rows: 0,
    valid_rows: 0,
    invalid_rows: 0,
    persisted_rows: 0,
    skipped_rows: 0,
    conflict_rows: 0,
    has_duplicate_files: false,
    created_at: '2026-12-16T05:00:00Z',
    started_at: null,
    completed_at: null,
    error_summary: null,
    correlation_id: 'corr-123',
    files: [
      {
        id: 'file-1',
        original_filename: 'invoices_jan.csv',
        content_type: 'text/csv',
        file_size_bytes: 128,
        file_hash: 'a'.repeat(64),
        column_mapping_id: null,
        duplicate_warning: null,
        created_at: '2026-12-16T05:00:00Z',
      },
    ],
    ...overrides,
  }
}

describe('Data Imports WP-02', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    setApiAuthHandlers(null)
  })

  it('sends FormData without forcing application/json Content-Type', async () => {
    setApiAuthHandlers({
      getAccessToken: () => 'access-token-123',
      getActiveWorkspaceId: () => 'ws-abc',
      refreshAccessToken: async () => null,
    })

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ batch: makeBatchDetail() }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const formData = new FormData()
    formData.append('document_type', 'invoice')
    formData.append(
      'files',
      new File(['a,b\n1,2\n'], 'test.csv', { type: 'text/csv' }),
    )

    await apiClient.post('/api/v1/imports/batches', formData, {
      timeoutMs: 60_000,
    })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const init = fetchSpy.mock.calls[0][1] as RequestInit
    const headers = init.headers as Record<string, string>
    expect(init.body).toBeInstanceOf(FormData)
    expect(headers['Content-Type']).toBeUndefined()
    expect(headers.Authorization).toBe('Bearer access-token-123')
    expect(headers['X-Workspace-ID']).toBe('ws-abc')
  })

  it('allows analyst upload with duplicate warning and retry on failure', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'analyst' },
    })

    const historyResponse: PaginatedImportBatchesResponse = {
      items: [makeBatchDetail()],
      total: 1,
      limit: 10,
      offset: 0,
    }
    vi.spyOn(importsApi, 'listBatches').mockResolvedValue(historyResponse)

    const duplicateDetail = makeBatchDetail({
      id: 'batch-2222',
      has_duplicate_files: true,
      files: [
        {
          id: 'file-2',
          original_filename: 'invoices_jan_copy.csv',
          content_type: 'text/csv',
          file_size_bytes: 128,
          file_hash: 'a'.repeat(64),
          column_mapping_id: null,
          duplicate_warning: {
            is_duplicate: true,
            previous_import_file_id: 'file-1',
            previous_import_batch_id: 'batch-1111',
            previous_uploaded_at: '2026-12-15T10:00:00Z',
            previous_filename: 'invoices_jan.csv',
            message: 'Duplicate SHA-256 detected.',
          },
          created_at: '2026-12-16T05:10:00Z',
        },
      ],
    })

    const uploadSpy = vi
      .spyOn(importsApi, 'uploadBatch')
      .mockRejectedValueOnce(new Error('Temporary failure'))
      .mockResolvedValueOnce(duplicateDetail)

    render(
      <MemoryRouter initialEntries={['/data-imports']}>
        <Routes>
          <Route path="/data-imports" element={<DataImportsPage />} />
          <Route path="/data-imports/:batchId" element={<DataImportsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('invoices_jan.csv')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /New Import/i }))
    const fileInput = screen.getByLabelText('Choose import files')
    const csvFile = new File(['invoice_no,amount\nINV-1,10\n'], 'invoices_jan_copy.csv', {
      type: 'text/csv',
    })
    fireEvent.change(fileInput, { target: { files: [csvFile] } })

    fireEvent.click(screen.getByRole('button', { name: 'Upload Import Batch' }))
    expect(await screen.findByRole('button', { name: /Retry Upload/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Retry Upload/i }))
    await waitFor(() => {
      expect(uploadSpy).toHaveBeenCalledTimes(2)
    })
    expect(
      await screen.findByText(/Duplicate file content detected in this workspace/i),
    ).toBeInTheDocument()
  })

  it('restricts reviewer role to read-only history and batch details', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'reviewer' },
    })

    vi.spyOn(importsApi, 'listBatches').mockResolvedValue({
      items: [makeBatchDetail()],
      total: 1,
      limit: 10,
      offset: 0,
    })
    vi.spyOn(importsApi, 'getBatchDetail').mockResolvedValue(makeBatchDetail())

    render(
      <MemoryRouter initialEntries={['/data-imports']}>
        <Routes>
          <Route path="/data-imports" element={<DataImportsPage />} />
          <Route path="/data-imports/:batchId" element={<DataImportsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Read-Only (Reviewer)')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /New Import/i })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'View' }))
    expect(await screen.findByText(/Batch ID: batch-1111/i)).toBeInTheDocument()
  })

  it('uses extended upload/processing timeout for parse, normalize preview, validate, and commit', async () => {
    const postSpy = vi
      .spyOn(apiClient, 'post')
      .mockResolvedValue({ data: {} as never, correlationId: null, status: 200 })

    await importsApi.parseFile('file-1')
    await importsApi.normalizeFilePreview('file-1')
    await importsApi.validateBatch('batch-1')
    await transactionsApi.commitImportBatch('batch-1')

    expect(postSpy).toHaveBeenCalledTimes(4)
    for (const call of postSpy.mock.calls) {
      expect(call[2]).toEqual(
        expect.objectContaining({ timeoutMs: IMPORT_UPLOAD_TIMEOUT_MS }),
      )
    }
  })
})
