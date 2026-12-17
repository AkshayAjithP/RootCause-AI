import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TransactionsPage } from '../../pages/TransactionsPage'
import { ImportBatchDetailView } from '../../features/imports/ImportBatchDetail'
import { ApiClientError } from '../apiClient'
import { importsApi } from '../importsApi'
import { transactionsApi } from '../transactionsApi'

const mockUseAuth = vi.fn()

vi.mock('../../hooks/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}))

function setAuthRole(role: 'workspace_admin' | 'analyst' | 'reviewer', workspaceId = 'ws-1') {
  mockUseAuth.mockReturnValue({
    user: { id: 'u-1', username: 'user1', full_name: 'Test User', is_super_admin: false },
    activeMembership: { workspace_id: workspaceId, role },
  })
}

describe('TransactionsPage (WP-06.5)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders ledger, supports filters, error retry, and workspace switching', async () => {
    setAuthRole('analyst', 'ws-1')
    vi.spyOn(transactionsApi, 'listVendors').mockResolvedValue({
      items: [
        {
          id: 'v-1',
          workspace_id: 'ws-1',
          vendor_code: 'V-1',
          canonical_name: 'Acme Corp',
          normalized_name: 'acme corp',
          tax_id: null,
          is_active: true,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 200,
      offset: 0,
    })

    const listSpy = vi
      .spyOn(transactionsApi, 'listTransactions')
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValue({
        items: [
          {
            id: 'po-1',
            workspace_id: 'ws-1',
            document_type: 'purchase_order',
            document_number: 'PO-1001',
            vendor_id: 'v-1',
            vendor_name: 'Acme Corp',
            vendor_code: 'V-1',
            currency: 'USD',
            amount: '250.00',
            document_date: '2026-12-01',
            status: 'open',
            revision_number: 1,
            document_subtype: null,
            financial_direction: null,
            reference_po: null,
            reference_gr: null,
            reference_invoice: null,
            created_at: '2026-12-16T00:00:00Z',
          },
        ],
        total: 1,
        limit: 25,
        offset: 0,
      })

    const { rerender } = render(
      <MemoryRouter initialEntries={['/transactions']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    // Initial error state + Retry
    expect(
      await screen.findByText('Unable to load financial transactions.'),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /try again|retry/i }))

    expect(await screen.findByText('PO-1001')).toBeInTheDocument()
    expect(screen.getByText('USD 250.00')).toBeInTheDocument()

    // Filter by search
    fireEvent.change(screen.getByLabelText('Identifier / Reference'), {
      target: { value: 'PO-1001' },
    })
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(
        expect.objectContaining({ search: 'PO-1001' }),
        expect.any(Object),
      )
    })

    // Switch workspace -> triggers fresh load
    setAuthRole('analyst', 'ws-2')
    rerender(
      <MemoryRouter initialEntries={['/transactions']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )
    await waitFor(() => {
      expect(listSpy.mock.calls.length).toBeGreaterThanOrEqual(3)
    })
  })

  it('renders transaction detail with lines, provenance, and revisions', async () => {
    setAuthRole('reviewer', 'ws-1')
    vi.spyOn(transactionsApi, 'getTransactionDetail').mockResolvedValue({
      document: {
        id: 'inv-1',
        workspace_id: 'ws-1',
        document_type: 'invoice',
        document_number: 'INV-500',
        vendor_id: 'v-1',
        vendor_name: 'Acme Corp',
        vendor_code: 'V-1',
        currency: 'USD',
        amount: '100.00',
        document_date: '2026-12-10',
        status: 'open',
        revision_number: 2,
        document_subtype: 'standard_invoice',
        financial_direction: 'debit',
        reference_po: 'PO-1001',
        reference_gr: 'GR-1',
        reference_invoice: null,
        created_at: '2026-12-16T00:00:00Z',
      },
      header_details: { invoice_number: 'INV-500', currency: 'USD' },
      lines: [
        {
          id: 'line-1',
          line_number: 1,
          item_reference: null,
          description: 'Consulting Services',
          quantity: '1.0000',
          unit_of_measure: null,
          unit_price: '100.0000',
          tax_amount: null,
          line_total: '100.0000',
          po_line_number_ref: 1,
          purchase_order_line_id: 'pol-1',
          receipt_date: null,
        },
      ],
      link_states: [
        {
          id: 'ls-1',
          workspace_id: 'ws-1',
          link_type: 'invoice_to_po',
          goods_receipt_id: null,
          invoice_id: 'inv-1',
          payment_id: null,
          target_purchase_order_id: 'po-1',
          target_goods_receipt_id: null,
          target_invoice_id: null,
          external_reference: 'PO-1001',
          status: 'matched',
          candidate_ids: [],
          mismatch_reason: null,
          resolved_by_user_id: null,
          resolved_at: null,
          updated_at: '2026-12-16T00:00:00Z',
        },
      ],
      invoice_gr_links: [],
      link_history: [],
      revisions: [
        {
          id: 'rev-1',
          revision_number: 2,
          change_type: 'confirmed_update',
          import_batch_id: 'b-1',
          import_record_id: 'r-1',
          confirmed_by_user_id: 'u-1',
          confirmed_at: '2026-12-16T00:00:00Z',
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      provenance: [
        {
          import_record_id: 'r-1',
          import_batch_id: 'b-1',
          import_file_id: 'f-1',
          original_filename: 'invoices_dec.csv',
          row_number: 4,
          status: 'persisted',
        },
      ],
    })

    render(
      <MemoryRouter initialEntries={['/transactions/invoice/inv-1']}>
        <Routes>
          <Route
            path="/transactions/:documentType/:documentId"
            element={<TransactionsPage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(
      await screen.findByRole('heading', { name: 'INV-500' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Read-Only (Reviewer)')).toBeInTheDocument()
    expect(screen.getByText('Consulting Services')).toBeInTheDocument()
    expect(screen.getByText('invoices_dec.csv')).toBeInTheDocument()
    expect(screen.getByText(/Row #4/)).toBeInTheDocument()
    expect(screen.getByText('confirmed_update')).toBeInTheDocument()
  })

  it('supports vendor resolution and hides mutations from reviewer', async () => {
    setAuthRole('analyst', 'ws-1')
    vi.spyOn(transactionsApi, 'listVendors').mockResolvedValue({
      items: [
        {
          id: 'v-1',
          workspace_id: 'ws-1',
          vendor_code: 'V-1',
          canonical_name: 'Acme Corp',
          normalized_name: 'acme corp',
          tax_id: null,
          is_active: true,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'listVendorResolutions').mockResolvedValue({
      items: [
        {
          id: 'vc-1',
          workspace_id: 'ws-1',
          import_batch_id: 'b-1',
          vendor_code_raw: 'V-1',
          vendor_name_raw: 'Acme Alias',
          ambiguity_reason: 'Code matches V-1 while name differs',
          candidate_vendor_ids: ['v-1'],
          status: 'pending',
          resolved_vendor_id: null,
          save_alias: false,
          resolved_by_user_id: null,
          resolved_at: null,
          resolution_reason: null,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'getVendorResolutionDetail').mockResolvedValue({
      id: 'vc-1',
      workspace_id: 'ws-1',
      import_batch_id: 'b-1',
      vendor_code_raw: 'V-1',
      vendor_name_raw: 'Acme Alias',
      ambiguity_reason: 'Code matches V-1 while name differs',
      candidate_vendor_ids: ['v-1'],
      status: 'pending',
      resolved_vendor_id: null,
      save_alias: false,
      resolved_by_user_id: null,
      resolved_at: null,
      resolution_reason: null,
      created_at: '2026-12-16T00:00:00Z',
      candidate_vendors: [
        {
          id: 'v-1',
          workspace_id: 'ws-1',
          vendor_code: 'V-1',
          canonical_name: 'Acme Corp',
          normalized_name: 'acme corp',
          tax_id: null,
          is_active: true,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      held_records: [],
    })
    const resolveSpy = vi
      .spyOn(transactionsApi, 'resolveVendorCase')
      .mockResolvedValue({
        id: 'vc-1',
        workspace_id: 'ws-1',
        import_batch_id: 'b-1',
        vendor_code_raw: 'V-1',
        vendor_name_raw: 'Acme Alias',
        ambiguity_reason: 'Code matches V-1 while name differs',
        candidate_vendor_ids: ['v-1'],
        status: 'resolved',
        resolved_vendor_id: 'v-1',
        save_alias: true,
        resolved_by_user_id: 'u-1',
        resolved_at: '2026-12-16T01:00:00Z',
        resolution_reason: 'Confirmed',
        created_at: '2026-12-16T00:00:00Z',
      })

    const { rerender } = render(
      <MemoryRouter initialEntries={['/transactions?tab=vendor-resolutions']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByText('Acme Alias'))
    expect(await screen.findByLabelText('Resolution Reason')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Resolution Reason'), {
      target: { value: 'Confirmed alias' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm Resolution' }))

    await waitFor(() => {
      expect(resolveSpy).toHaveBeenCalledWith(
        'vc-1',
        expect.objectContaining({
          action: 'select_existing',
          vendor_id: 'v-1',
          reason: 'Confirmed alias',
        }),
      )
    })

    // Reviewer cannot see resolution action buttons
    setAuthRole('reviewer', 'ws-1')
    rerender(
      <MemoryRouter initialEntries={['/transactions?tab=vendor-resolutions']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.queryByRole('button', { name: 'Confirm Resolution' })).not.toBeInTheDocument()
  })

  it('supports change-set comparison, accept confirmation, and relationship manual actions', async () => {
    setAuthRole('workspace_admin', 'ws-1')
    vi.spyOn(transactionsApi, 'listChangeSets').mockResolvedValue({
      items: [
        {
          id: 'cs-1',
          workspace_id: 'ws-1',
          import_batch_id: 'b-1',
          document_type: 'invoice',
          purchase_order_id: null,
          goods_receipt_id: null,
          invoice_id: 'inv-1',
          payment_id: null,
          base_revision_number: 1,
          status: 'pending',
          diff_summary_json: {
            header_changes: {
              total_amount: { old: '100.00', new: '125.00' },
            },
          },
          resolved_by_user_id: null,
          resolved_at: null,
          resolution_reason: null,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'getChangeSetDetail').mockResolvedValue({
      id: 'cs-1',
      workspace_id: 'ws-1',
      import_batch_id: 'b-1',
      document_type: 'invoice',
      purchase_order_id: null,
      goods_receipt_id: null,
      invoice_id: 'inv-1',
      payment_id: null,
      base_revision_number: 1,
      status: 'pending',
      diff_summary_json: {
        header_changes: {
          total_amount: { old: '100.00', new: '125.00' },
        },
      },
      original_snapshot_json: { header: { total_amount: '100.00' }, lines: [] },
      proposed_snapshot_json: { header: { total_amount: '125.00' }, lines: [] },
      contributing_records: [],
      resolved_by_user_id: null,
      resolved_at: null,
      resolution_reason: null,
      created_at: '2026-12-16T00:00:00Z',
    })
    const resolveCsSpy = vi
      .spyOn(transactionsApi, 'resolveChangeSet')
      .mockResolvedValue({
        id: 'cs-1',
        workspace_id: 'ws-1',
        import_batch_id: 'b-1',
        document_type: 'invoice',
        purchase_order_id: null,
        goods_receipt_id: null,
        invoice_id: 'inv-1',
        payment_id: null,
        base_revision_number: 1,
        status: 'accepted',
        diff_summary_json: {},
        resolved_by_user_id: 'u-1',
        resolved_at: '2026-12-16T01:00:00Z',
        resolution_reason: 'Approved update',
        created_at: '2026-12-16T00:00:00Z',
      })

    render(
      <MemoryRouter initialEntries={['/transactions?tab=change-sets']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByText(/Changed: total_amount/))
    expect(await screen.findByText('Field-Level Differences')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Review Reason'), {
      target: { value: 'Approved update' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Accept Update' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Accept Change Set' }))

    await waitFor(() => {
      expect(resolveCsSpy).toHaveBeenCalledWith('cs-1', {
        action: 'accept',
        reason: 'Approved update',
      })
    })
  })

  it('renders relationships review tab and triggers manual link', async () => {
    setAuthRole('analyst', 'ws-1')
    vi.spyOn(transactionsApi, 'listLinkStates').mockResolvedValue({
      items: [
        {
          id: 'ls-1',
          workspace_id: 'ws-1',
          link_type: 'gr_to_po',
          goods_receipt_id: 'gr-1',
          invoice_id: null,
          payment_id: null,
          target_purchase_order_id: null,
          target_goods_receipt_id: null,
          target_invoice_id: null,
          external_reference: 'PO-999',
          status: 'unmatched',
          candidate_ids: ['po-999'],
          mismatch_reason: 'Missing PO',
          resolved_by_user_id: null,
          resolved_at: null,
          updated_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'listLinkHistory').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'listTransactions').mockResolvedValue({
      items: [
        {
          id: 'po-999',
          workspace_id: 'ws-1',
          document_type: 'purchase_order',
          document_number: 'PO-999',
          vendor_id: 'v-1',
          vendor_name: 'Acme Corp',
          vendor_code: 'V-1',
          currency: 'USD',
          amount: '100.00',
          document_date: '2026-12-01',
          status: 'open',
          revision_number: 1,
          document_subtype: null,
          financial_direction: null,
          reference_po: null,
          reference_gr: null,
          reference_invoice: null,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    })
    const manualSpy = vi
      .spyOn(transactionsApi, 'manualLink')
      .mockResolvedValue({
        id: 'ls-1',
        workspace_id: 'ws-1',
        link_type: 'gr_to_po',
        goods_receipt_id: 'gr-1',
        invoice_id: null,
        payment_id: null,
        target_purchase_order_id: 'po-999',
        target_goods_receipt_id: null,
        target_invoice_id: null,
        external_reference: 'PO-999',
        status: 'manually_linked',
        candidate_ids: [],
        mismatch_reason: 'Manual match',
        resolved_by_user_id: 'u-1',
        resolved_at: '2026-12-16T01:00:00Z',
        updated_at: '2026-12-16T01:00:00Z',
      })

    render(
      <MemoryRouter initialEntries={['/transactions?tab=relationships']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByRole('button', { name: 'Link' }))
    expect(await screen.findByLabelText('Target Document')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Reason'), {
      target: { value: 'Verified PO' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm Link' }))

    await waitFor(() => {
      expect(manualSpy).toHaveBeenCalledWith({
        link_type: 'gr_to_po',
        source_document_id: 'gr-1',
        target_document_id: 'po-999',
        reason: 'Verified PO',
      })
    })
  })

  it('shows unsupported document type error for invalid URL param and handles stale change-set 409', async () => {
    setAuthRole('analyst', 'ws-1')
    render(
      <MemoryRouter initialEntries={['/transactions/unknown_type/doc-1']}>
        <Routes>
          <Route
            path="/transactions/:documentType/:documentId"
            element={<TransactionsPage />}
          />
        </Routes>
      </MemoryRouter>,
    )
    expect(await screen.findByText('Unsupported document type')).toBeInTheDocument()

    // Stale change-set 409 handling
    vi.spyOn(transactionsApi, 'listChangeSets').mockResolvedValue({
      items: [
        {
          id: 'cs-stale',
          workspace_id: 'ws-1',
          import_batch_id: 'b-1',
          document_type: 'purchase_order',
          purchase_order_id: 'po-1',
          goods_receipt_id: null,
          invoice_id: null,
          payment_id: null,
          base_revision_number: 1,
          status: 'pending',
          diff_summary_json: {
            header_changes: { total_amount: { old: '50.00', new: '60.00' } },
          },
          resolved_by_user_id: null,
          resolved_at: null,
          resolution_reason: null,
          created_at: '2026-12-16T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(transactionsApi, 'getChangeSetDetail').mockResolvedValue({
      id: 'cs-stale',
      workspace_id: 'ws-1',
      import_batch_id: 'b-1',
      document_type: 'purchase_order',
      purchase_order_id: 'po-1',
      goods_receipt_id: null,
      invoice_id: null,
      payment_id: null,
      base_revision_number: 1,
      status: 'pending',
      diff_summary_json: {
        header_changes: { total_amount: { old: '50.00', new: '60.00' } },
      },
      original_snapshot_json: {},
      proposed_snapshot_json: {},
      contributing_records: [],
      resolved_by_user_id: null,
      resolved_at: null,
      resolution_reason: null,
      created_at: '2026-12-16T00:00:00Z',
    })
    vi.spyOn(transactionsApi, 'resolveChangeSet').mockRejectedValue(
      new ApiClientError({
        message: 'Change set is stale.',
        status: 409,
        code: 'STALE_CHANGE_SET',
      }),
    )

    render(
      <MemoryRouter initialEntries={['/transactions?tab=change-sets']}>
        <Routes>
          <Route path="/transactions" element={<TransactionsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByText(/Changed: total_amount/))
    fireEvent.change(await screen.findByLabelText('Review Reason'), {
      target: { value: 'Try accept' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Accept Update' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Accept Change Set' }))

    expect(
      await screen.findByText(/Change set is stale\. Reloading latest state\./),
    ).toBeInTheDocument()
  })

  it('commits validated batch from ImportBatchDetailView and hides commit from reviewer', async () => {
    vi.spyOn(importsApi, 'getBatchDetail').mockResolvedValue({
      id: 'b-val',
      workspace_id: 'ws-1',
      document_type: 'invoice',
      status: 'validated',
      uploaded_by: { id: 'u-1', username: 'analyst', full_name: 'Analyst' },
      file_count: 1,
      primary_filename: 'inv.csv',
      filenames: ['inv.csv'],
      total_size_bytes: 128,
      total_rows: 1,
      valid_rows: 1,
      invalid_rows: 0,
      persisted_rows: 0,
      skipped_rows: 0,
      conflict_rows: 0,
      has_duplicate_files: false,
      created_at: '2026-12-16T00:00:00Z',
      started_at: null,
      completed_at: null,
      error_summary: null,
      correlation_id: null,
      files: [],
    })
    vi.spyOn(importsApi, 'listBatchRecords').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
    })
    vi.spyOn(importsApi, 'listBatchIssues').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
    })
    const commitSpy = vi
      .spyOn(transactionsApi, 'commitImportBatch')
      .mockResolvedValue({
        batch_id: 'b-val',
        status: 'completed',
        total_rows: 1,
        persisted_rows: 1,
        skipped_rows: 0,
        conflict_rows: 0,
        invalid_rows: 0,
        documents_created: 1,
        lines_added: 1,
        change_sets_created: 0,
        vendor_cases_created: 0,
        group_errors: [],
      })

    const { rerender } = render(
      <MemoryRouter>
        <ImportBatchDetailView
          workspaceId="ws-1"
          batchId="b-val"
          canEditMapping
          onBack={vi.fn()}
          onSelectBatch={vi.fn()}
          onConfigureFileMapping={vi.fn()}
        />
      </MemoryRouter>,
    )

    fireEvent.click(
      await screen.findByRole('button', { name: 'Commit Validated Records' }),
    )
    await waitFor(() => {
      expect(commitSpy).toHaveBeenCalledWith('b-val')
    })
    expect(
      await screen.findByText(/Committed 1 document\(s\), 1 line\(s\)/),
    ).toBeInTheDocument()

    // Reviewer (canEditMapping=false) does not see Commit button
    rerender(
      <MemoryRouter>
        <ImportBatchDetailView
          workspaceId="ws-1"
          batchId="b-val"
          canEditMapping={false}
          onBack={vi.fn()}
          onSelectBatch={vi.fn()}
          onConfigureFileMapping={vi.fn()}
        />
      </MemoryRouter>,
    )
    expect(
      screen.queryByRole('button', { name: 'Commit Validated Records' }),
    ).not.toBeInTheDocument()
  })
})
