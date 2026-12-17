import { useEffect, useRef, useState } from 'react'
import { Check, X } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { transactionsApi } from '../../lib/transactionsApi'
import type {
  ChangeSetStatus,
  DocumentChangeSetDetail,
  DocumentChangeSetSummary,
} from '../../types/transactions'
import { formatDocTypeLabel, getChangeSetStatusBadge } from './transactionFormatters'

interface ChangeSetsPanelProps {
  workspaceId: string
  canMutate: boolean
}

export function ChangeSetsPanel({ workspaceId, canMutate }: ChangeSetsPanelProps) {
  const [statusFilter, setStatusFilter] = useState<ChangeSetStatus | ''>('pending')
  const [reloadToken, setReloadToken] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<DocumentChangeSetDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [reason, setReason] = useState('')
  const [pendingAction, setPendingAction] = useState<'accept' | 'reject' | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error'
    message: string
  } | null>(null)

  const [listState, setListState] = useState<{
    loadedKey: string | null
    items: DocumentChangeSetSummary[]
    total: number
    errorMessage: string | null
  }>({
    loadedKey: null,
    items: [],
    total: 0,
    errorMessage: null,
  })

  const seqRef = useRef(0)
  const requestKey = `${workspaceId}|${statusFilter}|${reloadToken}`
  const isLoading = listState.loadedKey !== requestKey

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()
    transactionsApi
      .listChangeSets(
        { status: statusFilter, limit: 50, offset: 0 },
        { signal: controller.signal },
      )
      .then((res) => {
        if (seq === seqRef.current) {
          setListState({
            loadedKey: requestKey,
            items: res.items,
            total: res.total,
            errorMessage: null,
          })
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || seq !== seqRef.current) return
        setListState({
          loadedKey: requestKey,
          items: [],
          total: 0,
          errorMessage:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to load document change sets.',
        })
      })
    return () => controller.abort()
  }, [requestKey, statusFilter])

  useEffect(() => {
    if (!selectedId) {
      return
    }
    const controller = new AbortController()
    transactionsApi
      .getChangeSetDetail(selectedId, { signal: controller.signal })
      .then((res) => {
        setDetail(res)
        setReason('')
        setDetailLoading(false)
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setDetail(null)
          setDetailLoading(false)
        }
      })
    return () => controller.abort()
  }, [selectedId, reloadToken])

  async function handleConfirmDecision() {
    if (!detail || !pendingAction || submitting) return
    const cleanReason = reason.trim()
    if (!cleanReason) {
      setFeedback({ type: 'error', message: 'Please provide a decision reason.' })
      setPendingAction(null)
      return
    }
    setSubmitting(true)
    setFeedback(null)
    try {
      await transactionsApi.resolveChangeSet(detail.id, {
        action: pendingAction,
        reason: cleanReason,
      })
      setFeedback({
        type: 'success',
        message:
          pendingAction === 'accept'
            ? 'Change set accepted and document revision incremented.'
            : 'Change set rejected; original financial document preserved.',
      })
      setPendingAction(null)
      setSelectedId(null)
      setReloadToken((t) => t + 1)
    } catch (err) {
      const msg =
        err instanceof ApiClientError && err.code === 'STALE_CHANGE_SET'
          ? `${err.message} Reloading latest state.`
          : err instanceof ApiClientError
            ? err.message
            : 'Failed to resolve change set.'
      setFeedback({ type: 'error', message: msg })
      setPendingAction(null)
      setReloadToken((t) => t + 1)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <label
            htmlFor="cs-status-filter"
            className="text-xs font-medium text-ink-secondary dark:text-slate-300"
          >
            Status
          </label>
          <select
            id="cs-status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as ChangeSetStatus | '')}
            className="rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-1.5 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
          >
            <option value="pending">Pending Review</option>
            <option value="accepted">Accepted</option>
            <option value="rejected">Rejected</option>
            <option value="">All</option>
          </select>
        </div>
        <span className="text-xs text-ink-secondary dark:text-slate-300">
          {listState.total} change set{listState.total === 1 ? '' : 's'}
        </span>
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-lg border px-4 py-3 text-sm ${
            feedback.type === 'success'
              ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
              : 'border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200'
          }`}
        >
          {feedback.message}
        </div>
      )}

      {isLoading ? (
        <LoadingState title="Loading document change sets..." />
      ) : listState.errorMessage ? (
        <ErrorState
          description={listState.errorMessage}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : listState.items.length === 0 ? (
        <EmptyState
          title="No document change sets"
          description="No proposed document updates match this status filter."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-4">
            {listState.items.map((cs) => {
              const badge = getChangeSetStatusBadge(cs.status)
              const headerChanges = Object.keys(
                cs.diff_summary_json.header_changes ?? {},
              )
              return (
                <button
                  key={cs.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(cs.id)
                    setDetailLoading(true)
                  }}
                  className={`w-full rounded-xl border p-4 text-left transition-colors ${
                    cs.id === selectedId
                      ? 'border-accent dark:border-indigo-400 bg-surface-alt dark:bg-slate-800'
                      : 'border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 hover:bg-surface-alt/60 dark:bg-slate-800/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink dark:text-slate-100">
                      {formatDocTypeLabel(cs.document_type)}
                    </span>
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                  </div>
                  <div className="mt-1 text-xs text-ink-muted dark:text-slate-400">
                    Base Revision v{cs.base_revision_number}
                  </div>
                  <div className="mt-1.5 text-xs text-ink-secondary dark:text-slate-300">
                    {headerChanges.length > 0
                      ? `Changed: ${headerChanges.join(', ')}`
                      : 'Line-level differences'}
                  </div>
                </button>
              )
            })}
          </div>

          <div className="lg:col-span-8">
            {!selectedId ? (
              <Card>
                <p className="text-sm text-ink-secondary dark:text-slate-300">
                  Select a change set to compare original and proposed snapshots before
                  accepting or rejecting.
                </p>
              </Card>
            ) : detailLoading || !detail ? (
              <LoadingState title="Loading change-set comparison..." />
            ) : (
              <Card className="space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold text-ink dark:text-slate-100">
                      {formatDocTypeLabel(detail.document_type)} Change Set
                    </h3>
                    <p className="text-xs text-ink-secondary dark:text-slate-300">
                      Base Revision: v{detail.base_revision_number} · Contributing
                      Records: {detail.contributing_records.length}
                    </p>
                  </div>
                  <Badge variant={getChangeSetStatusBadge(detail.status).variant}>
                    {getChangeSetStatusBadge(detail.status).label}
                  </Badge>
                </div>

                {detail.diff_summary_json.header_changes &&
                  Object.keys(detail.diff_summary_json.header_changes).length > 0 && (
                    <div>
                      <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted dark:text-slate-400">
                        Field-Level Differences
                      </h4>
                      <div className="overflow-x-auto rounded-lg border border-sand/80 dark:border-slate-800">
                        <table className="min-w-full divide-y divide-sand/80 dark:divide-slate-800 text-xs">
                          <thead className="bg-surface-alt dark:bg-slate-800">
                            <tr>
                              <th className="px-3 py-2 text-left font-medium text-ink-secondary dark:text-slate-300">
                                Field
                              </th>
                              <th className="px-3 py-2 text-left font-medium text-ink-secondary dark:text-slate-300">
                                Original
                              </th>
                              <th className="px-3 py-2 text-left font-medium text-ink-secondary dark:text-slate-300">
                                Proposed
                              </th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                            {Object.entries(
                              detail.diff_summary_json.header_changes,
                            ).map(([field, vals]) => (
                              <tr key={field}>
                                <td className="px-3 py-2 font-medium text-ink dark:text-slate-100">
                                  {field}
                                </td>
                                <td className="px-3 py-2 font-mono text-ink-secondary dark:text-slate-300">
                                  {vals.old === null || vals.old === undefined
                                    ? '—'
                                    : String(vals.old)}
                                </td>
                                <td className="px-3 py-2 font-mono font-medium text-accent dark:text-indigo-400">
                                  {vals.new === null || vals.new === undefined
                                    ? '—'
                                    : String(vals.new)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div>
                    <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-muted dark:text-slate-400">
                      Original Snapshot
                    </h4>
                    <pre className="max-h-56 overflow-auto rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 p-3 text-[11px] text-ink-secondary dark:text-slate-300">
                      {JSON.stringify(detail.original_snapshot_json, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-muted dark:text-slate-400">
                      Proposed Snapshot
                    </h4>
                    <pre className="max-h-56 overflow-auto rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 p-3 text-[11px] text-ink dark:text-slate-100">
                      {JSON.stringify(detail.proposed_snapshot_json, null, 2)}
                    </pre>
                  </div>
                </div>

                {detail.status === 'pending' && canMutate && (
                  <div className="space-y-3 border-t border-sand/80 dark:border-slate-800 pt-4">
                    <div>
                      <label
                        htmlFor="cs-reason"
                        className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                      >
                        Review Reason
                      </label>
                      <input
                        id="cs-reason"
                        type="text"
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="Required audit reason for accepting or rejecting"
                        className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-wrap justify-end gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="border-red-300 text-red-700 hover:bg-red-50 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950/40"
                        disabled={submitting || !reason.trim()}
                        onClick={() => setPendingAction('reject')}
                      >
                        <X className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Reject Update
                      </Button>
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        disabled={submitting || !reason.trim()}
                        onClick={() => setPendingAction('accept')}
                      >
                        <Check className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Accept Update
                      </Button>
                    </div>
                  </div>
                )}

                {detail.status !== 'pending' && detail.resolution_reason && (
                  <div className="rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 p-3 text-xs text-ink-secondary dark:text-slate-300">
                    Decision Reason: {detail.resolution_reason}
                  </div>
                )}
              </Card>
            )}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={pendingAction !== null}
        title={
          pendingAction === 'accept'
            ? 'Accept document change set?'
            : 'Reject document change set?'
        }
        description={
          pendingAction === 'accept'
            ? 'This will atomically update the committed financial document and increment its revision number.'
            : 'The committed financial document will remain unchanged and contributing import records will be marked skipped.'
        }
        confirmLabel={
          pendingAction === 'accept' ? 'Accept Change Set' : 'Reject Change Set'
        }
        destructive={pendingAction === 'reject'}
        loading={submitting}
        onConfirm={handleConfirmDecision}
        onCancel={() => setPendingAction(null)}
      />
    </div>
  )
}
