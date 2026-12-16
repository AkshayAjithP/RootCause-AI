import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Play,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { importsApi } from '../../lib/importsApi'
import type {
  DecimalFormatHint,
  ImportBatchDetail,
  ImportRecordItem,
  ImportRecordStatus,
  ValidationIssueItem,
  ValidationSeverity,
} from '../../types/imports'

interface ImportValidationPanelProps {
  workspaceId: string
  batch: ImportBatchDetail
  canValidate: boolean
  onBatchUpdated: (updated: ImportBatchDetail) => void
}

const PAGE_SIZE = 25

function getRecordStatusBadge(status: ImportRecordStatus): {
  label: string
  variant: 'success' | 'danger' | 'warning' | 'neutral' | 'info'
} {
  switch (status) {
    case 'valid':
      return { label: 'Valid', variant: 'success' }
    case 'invalid':
      return { label: 'Invalid', variant: 'danger' }
    case 'duplicate_skipped':
      return { label: 'Duplicate Skipped', variant: 'neutral' }
    case 'conflict_pending':
      return { label: 'Conflict Pending', variant: 'warning' }
    case 'persisted':
      return { label: 'Persisted', variant: 'info' }
    case 'superseded':
      return { label: 'Superseded', variant: 'neutral' }
    case 'pending':
      return { label: 'Pending', variant: 'neutral' }
  }
}

export function ImportValidationPanel({
  workspaceId,
  batch,
  canValidate,
  onBatchUpdated,
}: ImportValidationPanelProps) {
  const [dateFormatHint, setDateFormatHint] = useState('')
  const [decimalFormatHint, setDecimalFormatHint] =
    useState<DecimalFormatHint>('auto')
  const [isValidating, setIsValidating] = useState(false)
  const [validateError, setValidateError] = useState<string | null>(null)

  const [activeTab, setActiveTab] = useState<'records' | 'issues'>('records')
  const [recordStatusFilter, setRecordStatusFilter] = useState<
    ImportRecordStatus | ''
  >('')
  const [issueSeverityFilter, setIssueSeverityFilter] = useState<
    ValidationSeverity | ''
  >('')
  const [offset, setOffset] = useState(0)
  const [refreshTick, setRefreshTick] = useState(0)

  const [listState, setListState] = useState<{
    loadedKey: string | null
    records: ImportRecordItem[]
    issues: ValidationIssueItem[]
    total: number
    error: string | null
  }>({
    loadedKey: null,
    records: [],
    issues: [],
    total: 0,
    error: null,
  })
  const seqRef = useRef(0)

  const allFilesMapped =
    batch.files.length > 0 &&
    batch.files.every((f) => f.column_mapping_id !== null)
  const canRunStatus =
    batch.status === 'pending' ||
    batch.status === 'failed' ||
    batch.status === 'validated'
  const showResults =
    batch.status === 'validated' ||
    batch.status === 'completed' ||
    batch.status === 'completed_with_errors' ||
    batch.total_rows > 0

  const requestKey = `${workspaceId}|${batch.id}|${activeTab}|${recordStatusFilter}|${issueSeverityFilter}|${offset}|${refreshTick}|${batch.status}`
  const isLoadingList = showResults && listState.loadedKey !== requestKey

  useEffect(() => {
    if (!showResults) {
      return
    }
    const seq = ++seqRef.current
    const controller = new AbortController()

    if (activeTab === 'records') {
      importsApi
        .listBatchRecords(
          batch.id,
          { status: recordStatusFilter, limit: PAGE_SIZE, offset },
          { signal: controller.signal },
        )
        .then((res) => {
          if (seq !== seqRef.current) {
            return
          }
          setListState({
            loadedKey: requestKey,
            records: Array.isArray(res?.items) ? res.items : [],
            issues: [],
            total: typeof res?.total === 'number' ? res.total : 0,
            error: null,
          })
        })
        .catch((err) => {
          if (seq !== seqRef.current || controller.signal.aborted) {
            return
          }
          setListState({
            loadedKey: requestKey,
            records: [],
            issues: [],
            total: 0,
            error:
              err instanceof ApiClientError
                ? err.message
                : 'Unable to load validation records.',
          })
        })
    } else {
      importsApi
        .listBatchIssues(
          batch.id,
          { severity: issueSeverityFilter, limit: PAGE_SIZE, offset },
          { signal: controller.signal },
        )
        .then((res) => {
          if (seq !== seqRef.current) {
            return
          }
          setListState({
            loadedKey: requestKey,
            records: [],
            issues: Array.isArray(res?.items) ? res.items : [],
            total: typeof res?.total === 'number' ? res.total : 0,
            error: null,
          })
        })
        .catch((err) => {
          if (seq !== seqRef.current || controller.signal.aborted) {
            return
          }
          setListState({
            loadedKey: requestKey,
            records: [],
            issues: [],
            total: 0,
            error:
              err instanceof ApiClientError
                ? err.message
                : 'Unable to load validation issues.',
          })
        })
    }

    return () => controller.abort()
  }, [
    showResults,
    batch.id,
    activeTab,
    recordStatusFilter,
    issueSeverityFilter,
    offset,
    requestKey,
  ])

  const handleValidate = async () => {
    setValidateError(null)
    setIsValidating(true)
    try {
      const updated = await importsApi.validateBatch(batch.id, {
        date_format: dateFormatHint || null,
        decimal_format: decimalFormatHint,
      })
      onBatchUpdated(updated)
      setOffset(0)
      setRefreshTick((n) => n + 1)
    } catch (err) {
      setValidateError(
        err instanceof ApiClientError
          ? err.message
          : 'Batch validation failed.',
      )
    } finally {
      setIsValidating(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(listState.total / PAGE_SIZE))
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1

  return (
    <Card className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-accent" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
              Financial Validation Engine
            </h3>
            <p className="text-xs text-ink-secondary dark:text-slate-400">
              Normalize, verify financial consistency, and check workspace duplicates before commit.
            </p>
          </div>
        </div>

        {canValidate && canRunStatus && (
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={isValidating || !allFilesMapped}
            onClick={() => void handleValidate()}
            className="gap-1.5"
          >
            {batch.status === 'failed' || batch.status === 'validated' ? (
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {isValidating
              ? 'Validating Batch...'
              : batch.status === 'failed'
                ? 'Retry Validation'
                : batch.status === 'validated'
                  ? 'Re-validate Batch'
                  : 'Validate Batch'}
          </Button>
        )}
      </div>

      {!allFilesMapped && (
        <p className="text-xs text-amber-800 dark:text-amber-300">
          All uploaded files in this batch must have a saved column mapping before validation can run.
        </p>
      )}

      {canValidate && canRunStatus && allFilesMapped && (
        <div className="grid grid-cols-1 gap-3 rounded-lg border border-sand bg-surface-alt/40 p-3 dark:border-slate-800 dark:bg-slate-900/40 sm:grid-cols-2">
          <div>
            <label
              htmlFor="batch-val-date-format"
              className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
            >
              Date Format Hint (Optional)
            </label>
            <select
              id="batch-val-date-format"
              value={dateFormatHint}
              disabled={isValidating}
              onChange={(e) => setDateFormatHint(e.target.value)}
              className="w-full rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
            >
              <option value="">Auto-detect (rejects ambiguous dates)</option>
              <option value="%d/%m/%Y">DD/MM/YYYY (%d/%m/%Y)</option>
              <option value="%m/%d/%Y">MM/DD/YYYY (%m/%d/%Y)</option>
              <option value="%Y-%m-%d">YYYY-MM-DD (%Y-%m-%d)</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="batch-val-decimal-format"
              className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
            >
              Decimal Format Hint (Optional)
            </label>
            <select
              id="batch-val-decimal-format"
              value={decimalFormatHint}
              disabled={isValidating}
              onChange={(e) =>
                setDecimalFormatHint(e.target.value as DecimalFormatHint)
              }
              className="w-full rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
            >
              <option value="auto">Auto-detect</option>
              <option value="dot_decimal">Dot Decimal (1,234.56)</option>
              <option value="comma_decimal">Comma Decimal (1.234,56)</option>
            </select>
          </div>
        </div>
      )}

      {validateError && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200"
        >
          {validateError}
        </div>
      )}

      {batch.error_summary && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200"
        >
          Last failure: {batch.error_summary}
        </div>
      )}

      {showResults && (
        <div className="space-y-4 border-t border-sand pt-4 dark:border-slate-800">
          <div className="flex flex-wrap gap-2">
            <Badge variant="neutral">Total: {batch.total_rows}</Badge>
            <Badge variant="success">Valid: {batch.valid_rows}</Badge>
            <Badge variant={batch.invalid_rows > 0 ? 'danger' : 'neutral'}>
              Invalid: {batch.invalid_rows}
            </Badge>
            <Badge variant={batch.skipped_rows > 0 ? 'info' : 'neutral'}>
              Duplicate Skipped: {batch.skipped_rows}
            </Badge>
            <Badge variant={batch.conflict_rows > 0 ? 'warning' : 'neutral'}>
              Conflicts: {batch.conflict_rows}
            </Badge>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1.5">
              <Button
                type="button"
                variant={activeTab === 'records' ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => {
                  setActiveTab('records')
                  setOffset(0)
                }}
              >
                Records
              </Button>
              <Button
                type="button"
                variant={activeTab === 'issues' ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => {
                  setActiveTab('issues')
                  setOffset(0)
                }}
              >
                Validation Issues
              </Button>
            </div>

            {activeTab === 'records' ? (
              <select
                aria-label="Filter records by status"
                value={recordStatusFilter}
                onChange={(e) => {
                  setRecordStatusFilter(
                    e.target.value as ImportRecordStatus | '',
                  )
                  setOffset(0)
                }}
                className="rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                <option value="">All record statuses</option>
                <option value="valid">Valid</option>
                <option value="invalid">Invalid</option>
                <option value="duplicate_skipped">Duplicate Skipped</option>
                <option value="conflict_pending">Conflict Pending</option>
              </select>
            ) : (
              <select
                aria-label="Filter issues by severity"
                value={issueSeverityFilter}
                onChange={(e) => {
                  setIssueSeverityFilter(
                    e.target.value as ValidationSeverity | '',
                  )
                  setOffset(0)
                }}
                className="rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                <option value="">All severities</option>
                <option value="error">Errors</option>
                <option value="warning">Warnings</option>
              </select>
            )}
          </div>

          {isLoadingList ? (
            <LoadingState title="Loading validation results..." />
          ) : listState.error ? (
            <ErrorState
              title="Unable to load validation results"
              description={listState.error}
            />
          ) : activeTab === 'records' ? (
            listState.records.length === 0 ? (
              <EmptyState
                title="No matching records"
                description="No import records match the selected status filter."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-sand text-left text-xs dark:divide-slate-800">
                  <thead>
                    <tr className="font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                      <th className="py-2 pr-3">Row #</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 pr-3">Normalized Summary</th>
                      <th className="py-2">Issues</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
                    {listState.records.map((rec) => {
                      const badge = getRecordStatusBadge(rec.status)
                      return (
                        <tr key={rec.id}>
                          <td className="py-2.5 pr-3 font-mono text-ink-muted dark:text-slate-400">
                            {rec.row_number}
                          </td>
                          <td className="py-2.5 pr-3">
                            <Badge variant={badge.variant}>{badge.label}</Badge>
                          </td>
                          <td className="max-w-[300px] truncate py-2.5 pr-3 text-ink dark:text-slate-200">
                            {rec.normalized_payload
                              ? Object.entries(rec.normalized_payload)
                                  .filter(([k]) => k !== 'unmapped_raw')
                                  .slice(0, 4)
                                  .map(([k, v]) => `${k}: ${String(v ?? '—')}`)
                                  .join(' · ')
                              : '—'}
                          </td>
                          <td className="py-2.5">
                            {rec.validation_issues.length === 0 ? (
                              <span className="text-ink-muted dark:text-slate-400">
                                None
                              </span>
                            ) : (
                              <ul className="space-y-1">
                                {rec.validation_issues.map((iss) => (
                                  <li
                                    key={iss.id}
                                    className={
                                      iss.severity === 'error'
                                        ? 'text-rose-700 dark:text-rose-300'
                                        : 'text-amber-700 dark:text-amber-300'
                                    }
                                  >
                                    <strong>{iss.issue_code}</strong>
                                    {iss.field_name ? ` (${iss.field_name})` : ''}:{' '}
                                    {iss.message}
                                  </li>
                                ))}
                              </ul>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )
          ) : listState.issues.length === 0 ? (
            <EmptyState
              title="No validation issues"
              description="No errors or warnings matched the selected filter."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-sand text-left text-xs dark:divide-slate-800">
                <thead>
                  <tr className="font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2 pr-3">Code</th>
                    <th className="py-2 pr-3">Field</th>
                    <th className="py-2 pr-3">Message</th>
                    <th className="py-2">Raw Value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
                  {listState.issues.map((iss) => (
                    <tr key={iss.id}>
                      <td className="py-2.5 pr-3">
                        <Badge
                          variant={iss.severity === 'error' ? 'danger' : 'warning'}
                          className="gap-1"
                        >
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                          {iss.severity}
                        </Badge>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-ink dark:text-slate-100">
                        {iss.issue_code}
                      </td>
                      <td className="py-2.5 pr-3 text-ink-secondary dark:text-slate-300">
                        {iss.field_name ?? '—'}
                      </td>
                      <td className="py-2.5 pr-3 text-ink dark:text-slate-200">
                        {iss.message}
                      </td>
                      <td className="py-2.5 font-mono text-ink-muted dark:text-slate-400">
                        {iss.raw_value ?? '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {listState.total > PAGE_SIZE && (
            <div className="flex items-center justify-between border-t border-sand pt-3 text-xs text-ink-secondary dark:border-slate-800 dark:text-slate-400">
              <span>
                Page {currentPage} of {totalPages} ({listState.total} total)
              </span>
              <div className="flex gap-2">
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
                  disabled={offset + PAGE_SIZE >= listState.total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >
                  Next
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Card>
  )
}
