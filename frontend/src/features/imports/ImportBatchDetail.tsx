import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, CheckCircle2, FileSpreadsheet } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { importsApi } from '../../lib/importsApi'
import { transactionsApi } from '../../lib/transactionsApi'
import type { ImportBatchDetail } from '../../types/imports'
import type { CommitBatchResponse } from '../../types/transactions'
import { ImportValidationPanel } from './ImportValidationPanel'
import {
  formatDocumentType,
  formatFileSize,
  formatTimestamp,
  getBatchStatusBadge,
} from './importFormatters'

interface ImportBatchDetailProps {
  workspaceId: string
  batchId: string
  canEditMapping: boolean
  onBack: () => void
  onSelectBatch: (batchId: string) => void
  onConfigureFileMapping: (fileId: string) => void
}

export function ImportBatchDetailView({
  workspaceId,
  batchId,
  canEditMapping,
  onBack,
  onSelectBatch,
  onConfigureFileMapping,
}: ImportBatchDetailProps) {
  const [state, setState] = useState<{
    loadedKey: string | null
    batch: ImportBatchDetail | null
    errorMessage: string | null
  }>({
    loadedKey: null,
    batch: null,
    errorMessage: null,
  })
  const [committing, setCommitting] = useState(false)
  const [commitResult, setCommitResult] = useState<CommitBatchResponse | null>(null)
  const [commitError, setCommitError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const requestSeqRef = useRef(0)

  const requestKey = `${workspaceId}|${batchId}|${reloadToken}`
  const isLoading = state.loadedKey !== requestKey

  async function handleCommitBatch() {
    if (committing) return
    setCommitting(true)
    setCommitError(null)
    try {
      const res = await transactionsApi.commitImportBatch(batchId)
      setCommitResult(res)
      setReloadToken((t) => t + 1)
    } catch (err) {
      setCommitError(
        err instanceof ApiClientError
          ? err.message
          : 'Failed to commit validated records.',
      )
    } finally {
      setCommitting(false)
    }
  }

  useEffect(() => {
    const seq = ++requestSeqRef.current
    const controller = new AbortController()

    importsApi
      .getBatchDetail(batchId, { signal: controller.signal })
      .then((res) => {
        if (seq === requestSeqRef.current) {
          setState({
            loadedKey: requestKey,
            batch: res,
            errorMessage: null,
          })
        }
      })
      .catch((err) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) {
          return
        }
        setState({
          loadedKey: requestKey,
          batch: null,
          errorMessage:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to load import batch details.',
        })
      })

    return () => controller.abort()
  }, [workspaceId, batchId, requestKey])

  const { batch, errorMessage } = state

  if (isLoading) {
    return <LoadingState title="Loading import batch details..." />
  }

  if (errorMessage || !batch) {
    return (
      <div className="space-y-4">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back to Import History
        </Button>
        <ErrorState
          title="Import batch unavailable"
          description={errorMessage ?? 'Import batch was not found in this workspace.'}
        />
      </div>
    )
  }

  const statusBadge = getBatchStatusBadge(batch.status)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back to Import History
        </Button>
        <div className="flex items-center gap-2">
          {canEditMapping &&
            (batch.status === 'validated' ||
              (batch.status === 'failed' && batch.valid_rows > 0)) && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={committing}
                onClick={handleCommitBatch}
              >
                <CheckCircle2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {committing ? 'Committing...' : 'Commit Validated Records'}
              </Button>
            )}
          <Badge variant={statusBadge.variant}>{statusBadge.label}</Badge>
        </div>
      </div>

      {commitError && (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200"
        >
          {commitError}
        </div>
      )}

      {commitResult && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200"
        >
          <span>
            Committed {commitResult.documents_created} document(s),{' '}
            {commitResult.lines_added} line(s), {commitResult.skipped_rows}{' '}
            skipped, {commitResult.change_sets_created} change set(s),{' '}
            {commitResult.vendor_cases_created} vendor case(s).
          </span>
          <div className="flex gap-3 text-xs font-semibold underline">
            <Link to="/transactions">View Transactions</Link>
            {commitResult.change_sets_created > 0 && (
              <Link to="/transactions?tab=change-sets">Review Change Sets</Link>
            )}
            {commitResult.vendor_cases_created > 0 && (
              <Link to="/transactions?tab=vendor-resolutions">
                Resolve Vendors
              </Link>
            )}
          </div>
        </div>
      )}

      <Card className="space-y-4">
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-ink dark:text-slate-100">
              {formatDocumentType(batch.document_type)} Batch
            </h2>
            <p className="text-xs text-ink-muted dark:text-slate-400">
              Batch ID: {batch.id}
            </p>
          </div>
          {batch.correlation_id && (
            <span className="text-xs text-ink-muted dark:text-slate-400">
              Correlation ID: {batch.correlation_id}
            </span>
          )}
        </div>

        <dl className="grid grid-cols-2 gap-4 border-t border-sand pt-4 text-sm dark:border-slate-800 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-ink-muted dark:text-slate-400">Uploaded By</dt>
            <dd className="mt-0.5 font-medium text-ink dark:text-slate-100">
              {batch.uploaded_by.full_name}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted dark:text-slate-400">Uploaded At</dt>
            <dd className="mt-0.5 font-medium text-ink dark:text-slate-100">
              {formatTimestamp(batch.created_at)}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted dark:text-slate-400">Files & Size</dt>
            <dd className="mt-0.5 font-medium text-ink dark:text-slate-100">
              {batch.file_count} file(s) · {formatFileSize(batch.total_size_bytes)}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted dark:text-slate-400">Row Counts</dt>
            <dd className="mt-0.5 font-medium text-ink dark:text-slate-100">
              {batch.total_rows > 0
                ? `${batch.valid_rows} valid / ${batch.invalid_rows} invalid / ${batch.total_rows} total`
                : 'Awaiting validation'}
            </dd>
          </div>
        </dl>
      </Card>

      <ImportValidationPanel
        workspaceId={workspaceId}
        batch={batch}
        canValidate={canEditMapping}
        onBatchUpdated={(updated) =>
          setState({
            loadedKey: requestKey,
            batch: updated,
            errorMessage: null,
          })
        }
      />

      <Card className="space-y-3">
        <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
          Uploaded Files ({batch.files.length})
        </h3>
        <ul className="divide-y divide-sand dark:divide-slate-800">
          {batch.files.map((file) => (
            <li key={file.id} className="space-y-2 py-3">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-2">
                  <FileSpreadsheet
                    className="h-4 w-4 text-accent dark:text-indigo-400"
                    aria-hidden="true"
                  />
                  <span className="font-medium text-ink dark:text-slate-100">
                    {file.original_filename}
                  </span>
                  <Badge variant={file.column_mapping_id ? 'success' : 'neutral'}>
                    {file.column_mapping_id ? 'Mapped' : 'Unmapped'}
                  </Badge>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-ink-secondary dark:text-slate-400">
                    {formatFileSize(file.file_size_bytes)} · {file.content_type}
                  </span>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => onConfigureFileMapping(file.id)}
                  >
                    {canEditMapping ? 'Configure & Map' : 'View Mapping'}
                  </Button>
                </div>
              </div>

              <div className="text-xs text-ink-muted dark:text-slate-400">
                SHA-256:{' '}
                <code className="rounded bg-surface-alt px-1.5 py-0.5 font-mono text-[11px] dark:bg-slate-800">
                  {file.file_hash}
                </code>
              </div>

              {file.duplicate_warning && (
                <div className="flex flex-col gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>
                      Duplicate content: matches{' '}
                      <strong>{file.duplicate_warning.previous_filename}</strong>{' '}
                      uploaded{' '}
                      {formatTimestamp(file.duplicate_warning.previous_uploaded_at)}.
                    </span>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      onSelectBatch(file.duplicate_warning!.previous_import_batch_id)
                    }
                  >
                    View Previous Batch
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
