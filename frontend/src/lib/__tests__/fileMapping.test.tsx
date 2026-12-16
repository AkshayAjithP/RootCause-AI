import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DataImportsPage } from '../../pages/DataImportsPage'
import type { ParsedFilePreview, SavedFileMapping } from '../../types/imports'
import { importsApi } from '../importsApi'

const mockUseAuth = vi.fn()

vi.mock('../../hooks/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}))

function makeParsedPreview(overrides: Partial<ParsedFilePreview> = {}): ParsedFilePreview {
  return {
    file_id: 'file-1',
    import_batch_id: 'batch-1',
    original_filename: 'invoices.xlsx',
    document_type: 'invoice',
    format: 'xlsx',
    encoding: null,
    delimiter: null,
    worksheets: [
      { name: 'Invoices', index: 0, is_hidden: false, is_empty: false },
      { name: 'Summary', index: 1, is_hidden: true, is_empty: false },
    ],
    selected_worksheet: 'Invoices',
    header_detection: {
      selected_row_number: 2,
      confidence: 'high',
      reason: 'Row 2 has strong header structure.',
      candidate_rows: [2, 1],
    },
    columns: [
      {
        position: 0,
        raw_name: 'Invoice No',
        display_name: 'Invoice No',
        is_blank_header: false,
        is_duplicate_header: false,
        sample_values: ['INV-1'],
      },
      {
        position: 1,
        raw_name: 'Vendor Name',
        display_name: 'Vendor Name',
        is_blank_header: false,
        is_duplicate_header: false,
        sample_values: ['Acme'],
      },
      {
        position: 2,
        raw_name: 'Currency',
        display_name: 'Currency',
        is_blank_header: false,
        is_duplicate_header: false,
        sample_values: ['USD'],
      },
      {
        position: 3,
        raw_name: 'Total Amount',
        display_name: 'Total Amount',
        is_blank_header: false,
        is_duplicate_header: false,
        sample_values: ['100.00'],
      },
      {
        position: 4,
        raw_name: 'Invoice Date',
        display_name: 'Invoice Date',
        is_blank_header: false,
        is_duplicate_header: false,
        sample_values: ['2026-12-01'],
      },
    ],
    preview_rows: [
      {
        source_row_number: 3,
        cells: {
          'Invoice No': 'INV-1',
          'Vendor Name': 'Acme',
          Currency: 'USD',
          'Total Amount': '100.00',
          'Invoice Date': '2026-12-01',
        },
        raw_values: ['INV-1', 'Acme', 'USD', '100.00', '2026-12-01'],
        has_column_mismatch: false,
      },
    ],
    total_data_rows: 1,
    empty_row_count: 0,
    warnings: [],
    canonical_fields: [
      {
        name: 'invoice_number',
        label: 'Invoice / Credit Note Number',
        level: 'header',
        required_mode: 'always',
        expected_type: 'string',
        description: 'Invoice number',
      },
      {
        name: 'vendor_name_raw',
        label: 'Vendor Name',
        level: 'header',
        required_mode: 'always',
        expected_type: 'string',
        description: 'Vendor name',
      },
      {
        name: 'currency',
        label: 'Currency',
        level: 'header',
        required_mode: 'always',
        expected_type: 'string',
        description: 'Currency',
      },
      {
        name: 'total_amount',
        label: 'Total Amount',
        level: 'header',
        required_mode: 'always',
        expected_type: 'decimal',
        description: 'Total amount',
      },
      {
        name: 'invoice_date',
        label: 'Invoice Date',
        level: 'header',
        required_mode: 'always',
        expected_type: 'date',
        description: 'Invoice date',
      },
    ],
    suggestions: [
      {
        source_column: 'Invoice No',
        position: 0,
        suggested_canonical_field: 'invoice_number',
        confidence: 0.85,
        match_method: 'normalized_alias',
        requires_confirmation: false,
        candidate_fields: ['invoice_number'],
      },
      {
        source_column: 'Vendor Name',
        position: 1,
        suggested_canonical_field: 'vendor_name_raw',
        confidence: 0.85,
        match_method: 'normalized_alias',
        requires_confirmation: false,
        candidate_fields: ['vendor_name_raw'],
      },
      {
        source_column: 'Currency',
        position: 2,
        suggested_canonical_field: 'currency',
        confidence: 0.95,
        match_method: 'case_insensitive',
        requires_confirmation: false,
        candidate_fields: ['currency'],
      },
      {
        source_column: 'Total Amount',
        position: 3,
        suggested_canonical_field: 'total_amount',
        confidence: 0.85,
        match_method: 'normalized_alias',
        requires_confirmation: false,
        candidate_fields: ['total_amount'],
      },
      {
        source_column: 'Invoice Date',
        position: 4,
        suggested_canonical_field: 'invoice_date',
        confidence: 0.85,
        match_method: 'normalized_alias',
        requires_confirmation: false,
        candidate_fields: ['invoice_date'],
      },
    ],
    matching_templates: [
      {
        template: {
          id: 'tmpl-1',
          workspace_id: 'ws-1',
          document_type: 'invoice',
          name: 'ERP Standard Invoice',
          is_default: true,
          header_row_number: 2,
          worksheet_name: 'Invoices',
          delimiter: null,
          field_mappings: {
            invoice_number: 'Invoice No',
            vendor_name_raw: 'Vendor Name',
            currency: 'Currency',
            total_amount: 'Total Amount',
            invoice_date: 'Invoice Date',
          },
          source_columns_signature: ['Invoice No', 'Vendor Name', 'Currency', 'Total Amount', 'Invoice Date'],
          created_at: '2026-12-15T10:00:00Z',
          updated_at: '2026-12-15T10:00:00Z',
        },
        similarity_score: 1.0,
        matched_source_columns: 5,
        total_template_columns: 5,
        is_exact_structure_match: true,
      },
    ],
    saved_mapping: null,
    ...overrides,
  }
}

describe('File Parsing & Column Mapping Workspace (WP-03)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('parses file, switches worksheet, saves reusable template, and toggles mapped preview', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'analyst' },
    })

    const parseSpy = vi
      .spyOn(importsApi, 'parseFile')
      .mockResolvedValue(makeParsedPreview())

    const savedResponse: SavedFileMapping = {
      id: 'map-1',
      file_id: 'file-1',
      document_type: 'invoice',
      is_template: true,
      template_name: 'My Invoice Template',
      is_default: false,
      worksheet_name: 'Invoices',
      header_row_number: 2,
      delimiter: null,
      field_mappings: {
        invoice_number: 'Invoice No',
        vendor_name_raw: 'Vendor Name',
        currency: 'Currency',
        total_amount: 'Total Amount',
        invoice_date: 'Invoice Date',
      },
      unmapped_columns: [],
      updated_at: '2026-12-16T10:00:00Z',
    }
    const saveSpy = vi
      .spyOn(importsApi, 'saveFileMapping')
      .mockResolvedValue(savedResponse)

    render(
      <MemoryRouter initialEntries={['/data-imports/batch-1/files/file-1']}>
        <Routes>
          <Route
            path="/data-imports/:batchId/files/:fileId"
            element={<DataImportsPage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('invoices.xlsx')).toBeInTheDocument()
    expect(screen.getByText('High Confidence')).toBeInTheDocument()

    // Switch worksheet triggers re-parse
    fireEvent.change(screen.getByLabelText('Excel Worksheet'), {
      target: { value: 'Summary' },
    })
    await waitFor(() => {
      expect(parseSpy).toHaveBeenCalledWith(
        'file-1',
        { worksheet_name: 'Summary', header_row_number: null },
        expect.anything(),
      )
    })

    // Save as reusable template
    fireEvent.click(screen.getByLabelText('Save as reusable template'))
    fireEvent.change(screen.getByLabelText('Template name'), {
      target: { value: 'My Invoice Template' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Save Mapping/i }))

    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledWith(
        'file-1',
        expect.objectContaining({
          save_as_template_name: 'My Invoice Template',
          header_row_number: 2,
        }),
      )
    })

    expect(await screen.findByText(/Template: My Invoice Template/i)).toBeInTheDocument()
    // Automatically switched to Mapped Preview
    expect(screen.getByText('invoice_number')).toBeInTheDocument()
  })

  it('enforces read-only mapping view for reviewer role', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'reviewer' },
    })

    vi.spyOn(importsApi, 'parseFile').mockResolvedValue(makeParsedPreview())

    render(
      <MemoryRouter initialEntries={['/data-imports/batch-1/files/file-1']}>
        <Routes>
          <Route
            path="/data-imports/:batchId/files/:fileId"
            element={<DataImportsPage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('invoices.xlsx')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save Mapping/i })).not.toBeInTheDocument()
    expect(screen.getByLabelText('Map Invoice No')).toBeDisabled()
  })

  it('supports Normalized Preview with raw vs normalized comparison and ambiguity hints', async () => {
    mockUseAuth.mockReturnValue({
      activeWorkspaceId: 'ws-1',
      activeMembership: { workspace_id: 'ws-1', role: 'analyst' },
    })

    const savedMapping: SavedFileMapping = {
      id: 'map-1',
      file_id: 'file-1',
      document_type: 'invoice',
      is_template: false,
      template_name: null,
      is_default: false,
      worksheet_name: 'Invoices',
      header_row_number: 2,
      delimiter: null,
      field_mappings: {
        invoice_number: 'Invoice No',
        vendor_name_raw: 'Vendor Name',
        currency: 'Currency',
        total_amount: 'Total Amount',
        invoice_date: 'Invoice Date',
      },
      unmapped_columns: [],
      updated_at: '2026-12-16T10:00:00Z',
    }
    vi.spyOn(importsApi, 'parseFile').mockResolvedValue(
      makeParsedPreview({ saved_mapping: savedMapping }),
    )

    const normSpy = vi
      .spyOn(importsApi, 'normalizeFilePreview')
      .mockResolvedValueOnce({
        file_id: 'file-1',
        import_batch_id: 'batch-1',
        document_type: 'invoice',
        date_format: null,
        decimal_format: 'auto',
        total_preview_rows: 1,
        normalized_row_count: 0,
        failed_row_count: 1,
        field_issue_count: 1,
        mapped_fields: ['invoice_number', 'invoice_date'],
        rows: [
          {
            source_row_number: 3,
            row_hash: 'h'.repeat(64),
            status: 'failed',
            unmapped_raw: {},
            issue_count: 1,
            fields: [
              {
                canonical_field: 'invoice_number',
                source_column: 'Invoice No',
                raw_value: '000INV-1',
                normalized_value: '000INV-1',
                status: 'normalized',
                error_code: null,
                error_message: null,
                applied_rule: 'identifier_preserve_leading_zeros',
              },
              {
                canonical_field: 'invoice_date',
                source_column: 'Invoice Date',
                raw_value: '03/04/2026',
                normalized_value: null,
                status: 'ambiguous',
                error_code: 'AMBIGUOUS_DATE',
                error_message: 'Ambiguous date.',
                applied_rule: 'ambiguous_dmy_mdy',
              },
            ],
          },
        ],
      })
      .mockResolvedValueOnce({
        file_id: 'file-1',
        import_batch_id: 'batch-1',
        document_type: 'invoice',
        date_format: '%d/%m/%Y',
        decimal_format: 'auto',
        total_preview_rows: 1,
        normalized_row_count: 1,
        failed_row_count: 0,
        field_issue_count: 0,
        mapped_fields: ['invoice_number', 'invoice_date'],
        rows: [
          {
            source_row_number: 3,
            row_hash: 'h'.repeat(64),
            status: 'normalized',
            unmapped_raw: {},
            issue_count: 0,
            fields: [
              {
                canonical_field: 'invoice_number',
                source_column: 'Invoice No',
                raw_value: '000INV-1',
                normalized_value: '000INV-1',
                status: 'normalized',
                error_code: null,
                error_message: null,
                applied_rule: 'identifier_preserve_leading_zeros',
              },
              {
                canonical_field: 'invoice_date',
                source_column: 'Invoice Date',
                raw_value: '03/04/2026',
                normalized_value: '2026-04-03',
                status: 'normalized',
                error_code: null,
                error_message: null,
                applied_rule: 'explicit:%d/%m/%Y',
              },
            ],
          },
        ],
      })

    render(
      <MemoryRouter initialEntries={['/data-imports/batch-1/files/file-1']}>
        <Routes>
          <Route
            path="/data-imports/:batchId/files/:fileId"
            element={<DataImportsPage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('invoices.xlsx')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Normalized Preview' }))

    expect(await screen.findByText(/AMBIGUOUS_DATE/i)).toBeInTheDocument()
    expect(screen.getByText(/Raw: 000INV-1/i)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Date Format Hint'), {
      target: { value: '%d/%m/%Y' },
    })

    await waitFor(() => {
      expect(normSpy).toHaveBeenCalledTimes(2)
    })
    expect(await screen.findByText('2026-04-03')).toBeInTheDocument()
  })
})
