import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { importsApi } from '../../lib/importsApi'
import type {
  FinancialDocumentType,
  ImportBatchStatus,
  ImportBatchSummary,
} from '../../types/imports'
import {
  DOCUMENT_TYPE_OPTIONS,
  formatDocumentType,
  formatFileSize,
  formatTimestamp,
  getBatchStatusBadge,
} from './importFormatters'

interface ImportBatchHistoryProps {
  workspaceId: string
  refreshToken: number
  onSelectBatch: (batchId: string) => void
}

const PAGE_SIZE = 10

const STATUS_FILTER_OPTIONS: ReadonlyArray<{
  value: ImportBatchStatus | ''
  label: string
}> = [
  { value: '', label: 'All statuses' },
  { value: 'pending', label: 'Uploaded (Pending)' },
  { value: 'validating', label: 'Validating' },
  { value: 'validated', label: 'Validated' },
  { value: 'importing', label: 'Importing' },
  { value: 'completed', label: 'Completed' },
  { value: 'completed_with_errors', label: 'Completed with Errors' },
  { value: 'failed', label: 'Failed' },
]

export function ImportBatchHistory({
  workspaceId,
  refreshToken,
  onSelectBatch,
}: ImportBatchHistoryProps) {
  const [documentType, setDocumentType] = useState<FinancialDocumentType | ''>('')
  const [status, setStatus] = useState<ImportBatchStatus | ''>('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)

  const [state, setState] = useState<{
    loadedKey: string | null
    items: ImportBatchSummary[]
    total: number
    errorMessage: string | null
  }>({
    loadedKey: null,
    items: [],
    total: 0,
    errorMessage: null,
  })
  const requestSeqRef = useRef(0)

  const requestKey = `${workspaceId}|${documentType}|${status}|${search}|${offset}|${refreshToken}`
  const isLoading = state.loadedKey !== requestKey

  useEffect(() => {
    const seq = ++requestSeqRef.current
    const controller = new AbortController()

    importsApi
      .listBatches(
        {
          documentType,
          status,
          search,
          limit: PAGE_SIZE,
          offset,
        },
        { signal: controller.signal },
      )
      .then((res) => {
        if (seq !== requestSeqRef.current) {
          return
        }
        setState({
          loadedKey: requestKey,
          items: Array.isArray(res?.items) ? res.items : [],
          total: typeof res?.total === 'number' ? res.total : 0,
          errorMessage: null,
        })
      })
      .catch((err) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) {
          return
        }
        setState({
          loadedKey: requestKey,
          items: [],
          total: 0,
          errorMessage:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to load import history.',
        })
      })

    return () => controller.abort()
  }, [workspaceId, documentType, status, search, offset, refreshToken, requestKey])

  const { items, total, errorMessage } = state
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1

  return (
    <Card className="space-y-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-base font-semibold text-ink dark:text-slate-100">
            Import History
          </h2>
          <p className="text-xs text-ink-secondary dark:text-slate-400">
            Workspace-scoped financial file uploads and batch statuses.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted dark:text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setOffset(0)
              }}
              placeholder="Search filename..."
              aria-label="Search imports by filename"
              className="w-48 rounded-lg border border-sand bg-surface py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
            />
          </div>

          <select
            aria-label="Filter by document type"
            value={documentType}
            onChange={(e) => {
              setDocumentType(e.target.value as FinancialDocumentType | '')
              setOffset(0)
            }}
            className="rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            <option value="">All document types</option>
            {DOCUMENT_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by batch status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as ImportBatchStatus | '')
              setOffset(0)
            }}
            className="rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            {STATUS_FILTER_OPTIONS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {isLoading ? (
        <LoadingState title="Loading import batches..." />
      ) : errorMessage ? (
        <ErrorState
          title="Failed to load import history"
          description={errorMessage}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No import batches found"
          description="Upload CSV or Excel (.xlsx) financial files to create your first import batch."
        />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-sand text-left text-sm dark:divide-slate-800">
              <thead>
                <tr className="text-xs font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                  <th className="py-2.5 pr-4">File(s)</th>
                  <th className="py-2.5 pr-4">Document Type</th>
                  <th className="py-2.5 pr-4">Uploader</th>
                  <th className="py-2.5 pr-4">Uploaded</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 pr-4">Rows</th>
                  <th className="py-2.5 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
                {items.map((batch) => {
                  const statusBadge = getBatchStatusBadge(batch.status)
                  return (
                    <tr
                      key={batch.id}
                      className="hover:bg-surface-alt/50 dark:hover:bg-slate-900/40"
                    >
                      <td className="py-3 pr-4">
                        <div className="font-medium text-ink dark:text-slate-100">
                          {batch.primary_filename ?? 'Untitled batch'}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-muted dark:text-slate-400">
                          <span>
                            {batch.file_count}{' '}
                            {batch.file_count === 1 ? 'file' : 'files'} ·{' '}
                            {formatFileSize(batch.total_size_bytes)}
                          </span>
                          {batch.has_duplicate_files && (
                            <Badge variant="warning" className="gap-1">
                              <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                              Duplicate content
                            </Badge>
                          )}
                        </div>
                      </td>
                      <td className="py-3 pr-4 text-ink-secondary dark:text-slate-300">
                        {formatDocumentType(batch.document_type)}
                      </td>
                      <td className="py-3 pr-4 text-ink-secondary dark:text-slate-300">
                        {batch.uploaded_by.full_name}
                      </td>
                      <td className="py-3 pr-4 text-xs text-ink-secondary dark:text-slate-400">
                        {formatTimestamp(batch.created_at)}
                      </td>
                      <td className="py-3 pr-4">
                        <Badge variant={statusBadge.variant}>
                          {statusBadge.label}
                        </Badge>
                      </td>
                      <td className="py-3 pr-4 text-xs text-ink-secondary dark:text-slate-400">
                        {batch.total_rows > 0
                          ? `${batch.persisted_rows}/${batch.total_rows}`
                          : 'Pending parse'}
                      </td>
                      <td className="py-3 text-right">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => onSelectBatch(batch.id)}
                        >
                          View
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-sand pt-3 text-xs text-ink-secondary dark:border-slate-800 dark:text-slate-400">
            <span>
              Page {currentPage} of {totalPages} ({total} total)
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                Prev
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </>
      )}
    </Card>
  )
}
