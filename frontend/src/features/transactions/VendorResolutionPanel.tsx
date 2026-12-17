import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, UserPlus, XCircle } from 'lucide-react'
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
  VendorResolutionCaseDetail,
  VendorResolutionCaseSummary,
  VendorResolutionStatus,
  VendorSummary,
} from '../../types/transactions'
import { getVendorCaseStatusBadge } from './transactionFormatters'

interface VendorResolutionPanelProps {
  workspaceId: string
  canMutate: boolean
}

export function VendorResolutionPanel({
  workspaceId,
  canMutate,
}: VendorResolutionPanelProps) {
  const [statusFilter, setStatusFilter] = useState<VendorResolutionStatus | ''>('pending')
  const [reloadToken, setReloadToken] = useState(0)
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null)
  const [detail, setDetail] = useState<VendorResolutionCaseDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [vendors, setVendors] = useState<VendorSummary[]>([])
  const [mode, setMode] = useState<'select_existing' | 'create_new'>('select_existing')
  const [selectedVendorId, setSelectedVendorId] = useState('')
  const [saveAlias, setSaveAlias] = useState(false)
  const [newCanonicalName, setNewCanonicalName] = useState('')
  const [newVendorCode, setNewVendorCode] = useState('')
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error'
    message: string
  } | null>(null)
  const [confirmRejectOpen, setConfirmRejectOpen] = useState(false)

  const [listState, setListState] = useState<{
    loadedKey: string | null
    items: VendorResolutionCaseSummary[]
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
    const controller = new AbortController()
    transactionsApi
      .listVendors({ limit: 200 }, { signal: controller.signal })
      .then((res) => setVendors(res.items))
      .catch(() => {})
    return () => controller.abort()
  }, [workspaceId, reloadToken])

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()
    transactionsApi
      .listVendorResolutions(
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
              : 'Unable to load vendor resolution cases.',
        })
      })
    return () => controller.abort()
  }, [requestKey, statusFilter])

  useEffect(() => {
    if (!selectedCaseId) {
      return
    }
    const controller = new AbortController()
    transactionsApi
      .getVendorResolutionDetail(selectedCaseId, { signal: controller.signal })
      .then((res) => {
        setDetail(res)
        setSelectedVendorId(res.candidate_vendors[0]?.id ?? '')
        setNewCanonicalName(res.vendor_name_raw ?? '')
        setNewVendorCode(res.vendor_code_raw ?? '')
        setSaveAlias(false)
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
  }, [selectedCaseId, reloadToken])

  async function handleSubmitResolve(action: 'select_existing' | 'create_new' | 'reject') {
    if (!detail || submitting) return
    const cleanReason = reason.trim()
    if (!cleanReason) {
      setFeedback({ type: 'error', message: 'Please enter a resolution reason.' })
      return
    }
    setSubmitting(true)
    setFeedback(null)
    try {
      await transactionsApi.resolveVendorCase(detail.id, {
        action,
        vendor_id: action === 'select_existing' ? selectedVendorId || null : null,
        canonical_name: action === 'create_new' ? newCanonicalName.trim() : null,
        vendor_code: action === 'create_new' ? newVendorCode.trim() || null : null,
        save_alias: action === 'select_existing' ? saveAlias : false,
        reason: cleanReason,
      })
      setFeedback({
        type: 'success',
        message:
          action === 'reject'
            ? 'Vendor resolution case rejected.'
            : 'Vendor resolution applied and held records processed.',
      })
      setConfirmRejectOpen(false)
      setSelectedCaseId(null)
      setReloadToken((t) => t + 1)
    } catch (err) {
      setFeedback({
        type: 'error',
        message:
          err instanceof ApiClientError
            ? err.message
            : 'Failed to resolve vendor case.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <label
            htmlFor="vr-status-filter"
            className="text-xs font-medium text-ink-secondary dark:text-slate-300"
          >
            Status
          </label>
          <select
            id="vr-status-filter"
            value={statusFilter}
            onChange={(e) =>
              setStatusFilter(e.target.value as VendorResolutionStatus | '')
            }
            className="rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-1.5 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
          >
            <option value="pending">Pending</option>
            <option value="resolved">Resolved</option>
            <option value="rejected">Rejected</option>
            <option value="">All</option>
          </select>
        </div>
        <span className="text-xs text-ink-secondary dark:text-slate-300">
          {listState.total} case{listState.total === 1 ? '' : 's'}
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
        <LoadingState title="Loading vendor resolution cases..." />
      ) : listState.errorMessage ? (
        <ErrorState
          description={listState.errorMessage}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : listState.items.length === 0 ? (
        <EmptyState
          title="No vendor resolution cases"
          description="No ambiguous vendor identity cases match this filter."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-5">
            {listState.items.map((c) => {
              const badge = getVendorCaseStatusBadge(c.status)
              const active = c.id === selectedCaseId
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => {
                    setSelectedCaseId(c.id)
                    setDetailLoading(true)
                  }}
                  className={`w-full rounded-xl border p-4 text-left transition-colors ${
                    active
                      ? 'border-accent dark:border-indigo-400 bg-surface-alt dark:bg-slate-800'
                      : 'border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 hover:bg-surface-alt/60 dark:bg-slate-800/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink dark:text-slate-100">
                      {c.vendor_name_raw || c.vendor_code_raw || 'Unknown Vendor'}
                    </span>
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                  </div>
                  {c.vendor_code_raw && (
                    <div className="mt-1 text-xs text-ink-muted dark:text-slate-400">
                      Code: {c.vendor_code_raw}
                    </div>
                  )}
                  <p className="mt-1.5 line-clamp-2 text-xs text-ink-secondary dark:text-slate-300">
                    {c.ambiguity_reason}
                  </p>
                </button>
              )
            })}
          </div>

          <div className="lg:col-span-7">
            {!selectedCaseId ? (
              <Card>
                <p className="text-sm text-ink-secondary dark:text-slate-300">
                  Select a vendor resolution case to inspect held records and resolve
                  the vendor identity.
                </p>
              </Card>
            ) : detailLoading || !detail ? (
              <LoadingState title="Loading case details..." />
            ) : (
              <Card className="space-y-5">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-base font-semibold text-ink dark:text-slate-100">
                      {detail.vendor_name_raw || 'Unnamed Vendor'}
                    </h3>
                    <Badge variant={getVendorCaseStatusBadge(detail.status).variant}>
                      {getVendorCaseStatusBadge(detail.status).label}
                    </Badge>
                  </div>
                  <p className="mt-1 text-sm text-ink-secondary dark:text-slate-300">
                    {detail.ambiguity_reason}
                  </p>
                </div>

                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-muted dark:text-slate-400">
                    Held Import Records ({detail.held_records.length})
                  </h4>
                  <div className="mt-2 max-h-44 space-y-2 overflow-y-auto">
                    {detail.held_records.map((rec) => (
                      <div
                        key={rec.id}
                        className="rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 px-3 py-2 text-xs"
                      >
                        <div className="font-medium text-ink dark:text-slate-100">
                          Row #{rec.row_number} · {rec.status}
                        </div>
                        <pre className="mt-1 overflow-x-auto text-[11px] text-ink-secondary dark:text-slate-300">
                          {JSON.stringify(rec.normalized_payload ?? {}, null, 2)}
                        </pre>
                      </div>
                    ))}
                  </div>
                </div>

                {detail.status === 'pending' && canMutate && (
                  <div className="space-y-4 border-t border-sand/80 dark:border-slate-800 pt-4">
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        variant={mode === 'select_existing' ? 'primary' : 'secondary'}
                        size="sm"
                        onClick={() => setMode('select_existing')}
                      >
                        <CheckCircle2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Select Existing Vendor
                      </Button>
                      <Button
                        type="button"
                        variant={mode === 'create_new' ? 'primary' : 'secondary'}
                        size="sm"
                        onClick={() => setMode('create_new')}
                      >
                        <UserPlus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Create New Vendor
                      </Button>
                    </div>

                    {mode === 'select_existing' ? (
                      <div className="space-y-3">
                        <div>
                          <label
                            htmlFor="vr-select-vendor"
                            className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                          >
                            Workspace Vendor
                          </label>
                          <select
                            id="vr-select-vendor"
                            value={selectedVendorId}
                            onChange={(e) => setSelectedVendorId(e.target.value)}
                            className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                          >
                            <option value="">Choose a vendor...</option>
                            {vendors.map((v) => (
                              <option key={v.id} value={v.id}>
                                {v.canonical_name}
                                {v.vendor_code ? ` (${v.vendor_code})` : ''}
                              </option>
                            ))}
                          </select>
                        </div>

                        {detail.vendor_name_raw && (
                          <label className="flex items-center gap-2 text-xs text-ink-secondary dark:text-slate-300">
                            <input
                              type="checkbox"
                              checked={saveAlias}
                              onChange={(e) => setSaveAlias(e.target.checked)}
                              className="rounded border-sand dark:border-slate-700"
                            />
                            Save &ldquo;{detail.vendor_name_raw}&rdquo; as a confirmed
                            alias for this vendor
                          </label>
                        )}
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <div>
                          <label
                            htmlFor="vr-new-name"
                            className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                          >
                            Canonical Vendor Name
                          </label>
                          <input
                            id="vr-new-name"
                            type="text"
                            value={newCanonicalName}
                            onChange={(e) => setNewCanonicalName(e.target.value)}
                            className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="vr-new-code"
                            className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                          >
                            Vendor Code (optional)
                          </label>
                          <input
                            id="vr-new-code"
                            type="text"
                            value={newVendorCode}
                            onChange={(e) => setNewVendorCode(e.target.value)}
                            className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                          />
                        </div>
                      </div>
                    )}

                    <div>
                      <label
                        htmlFor="vr-reason"
                        className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                      >
                        Resolution Reason
                      </label>
                      <input
                        id="vr-reason"
                        type="text"
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="Explain why this vendor identity was confirmed or rejected"
                        className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                      />
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="border-red-300 text-red-700 hover:bg-red-50 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950/40"
                        disabled={submitting || !reason.trim()}
                        onClick={() => setConfirmRejectOpen(true)}
                      >
                        <XCircle className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Reject Case
                      </Button>
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        disabled={
                          submitting ||
                          (mode === 'select_existing' && !selectedVendorId) ||
                          (mode === 'create_new' && !newCanonicalName.trim())
                        }
                        onClick={() => handleSubmitResolve(mode)}
                      >
                        {submitting ? 'Resolving...' : 'Confirm Resolution'}
                      </Button>
                    </div>
                  </div>
                )}

                {detail.status !== 'pending' && detail.resolution_reason && (
                  <div className="rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 p-3 text-xs text-ink-secondary dark:text-slate-300">
                    Resolution Reason: {detail.resolution_reason}
                  </div>
                )}
              </Card>
            )}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmRejectOpen}
        title="Reject vendor resolution case?"
        description="Held import records will be marked as skipped and will not create financial documents."
        confirmLabel="Reject Case"
        destructive
        loading={submitting}
        onConfirm={() => handleSubmitResolve('reject')}
        onCancel={() => setConfirmRejectOpen(false)}
      />
    </div>
  )
}
