import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DataImportsPage } from '../../pages/DataImportsPage'
import type { ImportBatchDetail } from '../../types/imports'
import { importsApi } from '../importsApi'

const mockUseAuth = vi.fn()

vi.mock('../../hooks/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}))

function makeMappedBatch(overrides: Partial<ImportBatchDetail> = {}): ImportBatchDetail {
  return {
    id: 'batch-1',
    workspace_id: 'ws-1',
    document_type: 'invoice',
    status: 'pending',
    uploaded_by: { id: 'u1', username: 'analyst1', full_name: 'Alex Analyst' },
    file_count: 1,
    primary_filename: 'invoices.csv',
    filenames: ['invoices.csv'],
    total_size_bytes: 256,
    total_rows: 0,
    valid_rows: 0,
    invalid_rows: 0,
    persisted_rows: 0,
    skipped_rows: 0,
    conflict_rows: 0,
    has_duplicate_files: false,
    created_at: '2026-12-16T10:00:00Z',
    started_at: null,
    completed_at: null,
    error_summary: null,
    correlation_id: 'corr-1',
    files: [
      {
        id: 'file-1',
        original_filename: 'invoices.csv',
        content_type: 'text/csv',
        file_size_bytes: 256,
        file_hash: 'a'.repeat(64),
        column_mapping_id: 'map-1',
        duplicate_warning: null,
        created_at: '2026-12-16T10:00:00Z',
      },
    ],
    ...overrides,
  }
}

describe('Batch Validation & Issue Review UI (WP-05)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('allows analyst to validate a mapped batch and inspect records & issues', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'analyst' },
    })

    vi.spyOn(importsApi, 'getBatchDetail').mockResolvedValue(makeMappedBatch())
    const validateSpy = vi
      .spyOn(importsApi, 'validateBatch')
      .mockResolvedValue(
        makeMappedBatch({
          status: 'validated',
          total_rows: 2,
          valid_rows: 1,
          invalid_rows: 1,
        }),
      )
    vi.spyOn(importsApi, 'listBatchRecords').mockResolvedValue({
      items: [
        {
          id: 'rec-1',
          import_batch_id: 'batch-1',
          import_file_id: 'file-1',
          row_number: 2,
          row_hash: 'b'.repeat(64),
          status: 'invalid',
          conflict_reason: null,
          raw_payload: { invoice_no: 'INV-2' },
          normalized_payload: { invoice_number: 'INV-2' },
          validation_issues: [
            {
              id: 'iss-1',
              import_batch_id: 'batch-1',
              import_record_id: 'rec-1',
              severity: 'error',
              issue_code: 'INVOICE_TOTAL_MISMATCH',
              field_name: 'total_amount',
              message: 'Subtotal + tax mismatch',
              raw_value: '99.00',
              created_at: '2026-12-16T10:01:00Z',
            },
          ],
          created_at: '2026-12-16T10:01:00Z',
        },
      ],
      total: 1,
      limit: 25,
      offset: 0,
    })
    vi.spyOn(importsApi, 'listBatchIssues').mockResolvedValue({
      items: [
        {
          id: 'iss-1',
          import_batch_id: 'batch-1',
          import_record_id: 'rec-1',
          severity: 'error',
          issue_code: 'INVOICE_TOTAL_MISMATCH',
          field_name: 'total_amount',
          message: 'Subtotal + tax mismatch',
          raw_value: '99.00',
          created_at: '2026-12-16T10:01:00Z',
        },
      ],
      total: 1,
      limit: 25,
      offset: 0,
    })

    render(
      <MemoryRouter initialEntries={['/data-imports/batch-1']}>
        <Routes>
          <Route path="/data-imports/:batchId" element={<DataImportsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    const validateBtn = await screen.findByRole('button', { name: /Validate Batch/i })
    fireEvent.click(validateBtn)

    await waitFor(() => {
      expect(validateSpy).toHaveBeenCalledWith('batch-1', {
        date_format: null,
        decimal_format: 'auto',
      })
    })

    expect(await screen.findByText(/INVOICE_TOTAL_MISMATCH/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Validation Issues' }))
    expect(await screen.findByText('Subtotal + tax mismatch')).toBeInTheDocument()
  })

  it('hides Validate Batch button for reviewer while allowing record inspection', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'reviewer' },
    })

    vi.spyOn(importsApi, 'getBatchDetail').mockResolvedValue(
      makeMappedBatch({ status: 'validated', total_rows: 1, valid_rows: 1 }),
    )
    vi.spyOn(importsApi, 'listBatchRecords').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
    })

    render(
      <MemoryRouter initialEntries={['/data-imports/batch-1']}>
        <Routes>
          <Route path="/data-imports/:batchId" element={<DataImportsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Financial Validation Engine')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Validate Batch/i })).not.toBeInTheDocument()
  })
})
