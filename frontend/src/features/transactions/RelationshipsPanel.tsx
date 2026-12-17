import { useEffect, useRef, useState } from 'react'
import { ExternalLink, Link2, Unlink } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { transactionsApi } from '../../lib/transactionsApi'
import type { FinancialDocumentType } from '../../types/imports'
import type {
  DocumentLinkHistory,
  DocumentLinkState,
  DocumentLinkStatus,
  DocumentLinkType,
  TransactionSummary,
} from '../../types/transactions'
import { formatLinkTypeLabel, getLinkStatusBadge } from './transactionFormatters'

interface RelationshipsPanelProps {
  workspaceId: string
  canMutate: boolean
  onNavigateDocument: (docType: FinancialDocumentType, docId: string) => void
}

function sourceDocInfo(ls: DocumentLinkState): {
  type: FinancialDocumentType
  id: string
} | null {
  if (ls.goods_receipt_id) {
    return { type: 'goods_receipt', id: ls.goods_receipt_id }
  }
  if (ls.invoice_id) {
    return { type: 'invoice', id: ls.invoice_id }
  }
  if (ls.payment_id) {
    return { type: 'payment', id: ls.payment_id }
  }
  return null
}

function targetDocInfo(ls: DocumentLinkState): {
  type: FinancialDocumentType
  id: string
} | null {
  if (ls.target_purchase_order_id) {
    return { type: 'purchase_order', id: ls.target_purchase_order_id }
  }
  if (ls.target_goods_receipt_id) {
    return { type: 'goods_receipt', id: ls.target_goods_receipt_id }
  }
  if (ls.target_invoice_id) {
    return { type: 'invoice', id: ls.target_invoice_id }
  }
  return null
}

export function RelationshipsPanel({
  workspaceId,
  canMutate,
  onNavigateDocument,
}: RelationshipsPanelProps) {
  const [statusFilter, setStatusFilter] = useState<DocumentLinkStatus | ''>('')
  const [typeFilter, setTypeFilter] = useState<DocumentLinkType | ''>('')
  const [reloadToken, setReloadToken] = useState(0)

  const [linkModalState, setLinkModalState] = useState<{
    linkType: DocumentLinkType
    sourceId: string
  } | null>(null)
  const [targetId, setTargetId] = useState('')
  const [linkReason, setLinkReason] = useState('')
  const [unlinkCandidate, setUnlinkCandidate] = useState<DocumentLinkState | null>(
    null,
  )
  const [unlinkReason, setUnlinkReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error'
    message: string
  } | null>(null)

  const [targetOptions, setTargetOptions] = useState<TransactionSummary[]>([])
  const [history, setHistory] = useState<DocumentLinkHistory[]>([])
  const [state, setState] = useState<{
    loadedKey: string | null
    items: DocumentLinkState[]
    total: number
    errorMessage: string | null
  }>({
    loadedKey: null,
    items: [],
    total: 0,
    errorMessage: null,
  })

  const seqRef = useRef(0)
  const requestKey = `${workspaceId}|${statusFilter}|${typeFilter}|${reloadToken}`
  const isLoading = state.loadedKey !== requestKey

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()
    Promise.all([
      transactionsApi.listLinkStates(
        { status: statusFilter, linkType: typeFilter, limit: 50, offset: 0 },
        { signal: controller.signal },
      ),
      transactionsApi.listLinkHistory(
        { linkType: typeFilter, limit: 25, offset: 0 },
        { signal: controller.signal },
      ),
    ])
      .then(([statesRes, historyRes]) => {
        if (seq === seqRef.current) {
          setState({
            loadedKey: requestKey,
            items: statesRes.items,
            total: statesRes.total,
            errorMessage: null,
          })
          setHistory(historyRes.items)
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || seq !== seqRef.current) return
        setState({
          loadedKey: requestKey,
          items: [],
          total: 0,
          errorMessage:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to load relationship states.',
        })
      })
    return () => controller.abort()
  }, [requestKey, statusFilter, typeFilter])

  useEffect(() => {
    if (!linkModalState) {
      return
    }
    const targetType: FinancialDocumentType =
      linkModalState.linkType === 'gr_to_po' ||
      linkModalState.linkType === 'invoice_to_po'
        ? 'purchase_order'
        : linkModalState.linkType === 'invoice_to_gr'
          ? 'goods_receipt'
          : 'invoice'
    const controller = new AbortController()
    transactionsApi
      .listTransactions(
        { documentType: targetType, limit: 100 },
        { signal: controller.signal },
      )
      .then((res) => setTargetOptions(res.items))
      .catch(() => setTargetOptions([]))
    return () => controller.abort()
  }, [linkModalState])

  async function handleManualLink() {
    if (!linkModalState || !targetId || !linkReason.trim() || submitting) return
    setSubmitting(true)
    setFeedback(null)
    try {
      await transactionsApi.manualLink({
        link_type: linkModalState.linkType,
        source_document_id: linkModalState.sourceId,
        target_document_id: targetId,
        reason: linkReason.trim(),
      })
      setFeedback({
        type: 'success',
        message: 'Manual document link created and recorded in audit history.',
      })
      setLinkModalState(null)
      setTargetId('')
      setLinkReason('')
      setReloadToken((t) => t + 1)
    } catch (err) {
      setFeedback({
        type: 'error',
        message:
          err instanceof ApiClientError
            ? err.message
            : 'Unable to create manual link.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  async function handleManualUnlink() {
    if (!unlinkCandidate || submitting) return
    const src = sourceDocInfo(unlinkCandidate)
    if (!src) return
    const cleanReason = unlinkReason.trim() || 'Manual unlink from review queue'
    setSubmitting(true)
    setFeedback(null)
    try {
      await transactionsApi.manualUnlink({
        link_type: unlinkCandidate.link_type,
        source_document_id: src.id,
        target_document_id: unlinkCandidate.target_goods_receipt_id ?? null,
        reason: cleanReason,
      })
      setFeedback({
        type: 'success',
        message: 'Relationship unlinked; audit history preserved.',
      })
      setUnlinkCandidate(null)
      setUnlinkReason('')
      setReloadToken((t) => t + 1)
    } catch (err) {
      setFeedback({
        type: 'error',
        message:
          err instanceof ApiClientError
            ? err.message
            : 'Unable to unlink relationship.',
      })
      setUnlinkCandidate(null)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-center gap-4">
          <div>
            <label
              htmlFor="rel-status-filter"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Relationship Status
            </label>
            <select
              id="rel-status-filter"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as DocumentLinkStatus | '')
              }
              className="rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-1.5 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            >
              <option value="">All States</option>
              <option value="unmatched">Unmatched</option>
              <option value="ambiguous">Ambiguous</option>
              <option value="matched">Matched</option>
              <option value="manually_linked">Manually Linked</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="rel-type-filter"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Relationship Type
            </label>
            <select
              id="rel-type-filter"
              value={typeFilter}
              onChange={(e) =>
                setTypeFilter(e.target.value as DocumentLinkType | '')
              }
              className="rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-1.5 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            >
              <option value="">All Types</option>
              <option value="gr_to_po">Goods Receipt → PO</option>
              <option value="invoice_to_po">Invoice → PO</option>
              <option value="invoice_to_gr">Invoice ↔ Goods Receipt</option>
              <option value="payment_to_invoice">Payment → Invoice</option>
            </select>
          </div>
        </div>
      </Card>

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

      {linkModalState && canMutate && (
        <Card className="space-y-3 border-accent dark:border-indigo-400">
          <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
            Manual Link — {formatLinkTypeLabel(linkModalState.linkType)}
          </h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="rel-manual-target"
                className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
              >
                Target Document
              </label>
              <select
                id="rel-manual-target"
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
              >
                <option value="">Select target document...</option>
                {targetOptions.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {opt.document_number} · {opt.vendor_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="rel-manual-reason"
                className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
              >
                Reason
              </label>
              <input
                id="rel-manual-reason"
                type="text"
                value={linkReason}
                onChange={(e) => setLinkReason(e.target.value)}
                placeholder="Reason for manual link"
                className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setLinkModalState(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={submitting || !targetId || !linkReason.trim()}
              onClick={handleManualLink}
            >
              {submitting ? 'Linking...' : 'Confirm Link'}
            </Button>
          </div>
        </Card>
      )}

      {isLoading ? (
        <LoadingState title="Loading relationship states..." />
      ) : state.errorMessage ? (
        <ErrorState
          description={state.errorMessage}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : state.items.length === 0 ? (
        <EmptyState
          title="No relationship states"
          description="No document relationship records match the selected filters."
        />
      ) : (
        <Card className="overflow-hidden p-0">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-sand/80 dark:divide-slate-800 text-sm">
              <thead className="bg-surface-alt dark:bg-slate-800">
                <tr>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    Relationship
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    Status
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    External Ref / Reason
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-ink-secondary dark:text-slate-300">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                {state.items.map((ls) => {
                  const badge = getLinkStatusBadge(ls.status)
                  const src = sourceDocInfo(ls)
                  const tgt = targetDocInfo(ls)
                  return (
                    <tr key={ls.id}>
                      <td className="px-4 py-3">
                        <div className="font-medium text-ink dark:text-slate-100">
                          {formatLinkTypeLabel(ls.link_type)}
                        </div>
                        {src && (
                          <button
                            type="button"
                            onClick={() => onNavigateDocument(src.type, src.id)}
                            className="mt-0.5 inline-flex items-center gap-1 text-xs text-accent dark:text-indigo-400 hover:underline"
                          >
                            Source {src.id.slice(0, 8)}
                            <ExternalLink className="h-3 w-3" aria-hidden="true" />
                          </button>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={badge.variant}>{badge.label}</Badge>
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-secondary dark:text-slate-300">
                        <div>Ref: {ls.external_reference || '—'}</div>
                        {ls.mismatch_reason && (
                          <div className="mt-0.5 text-ink-muted dark:text-slate-400">
                            {ls.mismatch_reason}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          {tgt && (
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              onClick={() => onNavigateDocument(tgt.type, tgt.id)}
                            >
                              Target
                            </Button>
                          )}
                          {canMutate && src && (
                            <>
                              {(ls.status === 'unmatched' ||
                                ls.status === 'ambiguous' ||
                                ls.link_type === 'invoice_to_gr') && (
                                <Button
                                  type="button"
                                  variant="primary"
                                  size="sm"
                                  onClick={() => {
                                    setLinkModalState({
                                      linkType: ls.link_type,
                                      sourceId: src.id,
                                    })
                                    setTargetId(ls.candidate_ids[0] ?? '')
                                    setLinkReason('')
                                  }}
                                >
                                  <Link2 className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                                  Link
                                </Button>
                              )}
                              {(ls.status === 'matched' ||
                                ls.status === 'manually_linked') && (
                                <Button
                                  type="button"
                                  variant="outline"
                                  size="sm"
                                  className="border-red-300 text-red-700 hover:bg-red-50 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950/40"
                                  onClick={() => {
                                    setUnlinkCandidate(ls)
                                    setUnlinkReason('')
                                  }}
                                >
                                  <Unlink className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                                  Unlink
                                </Button>
                              )}
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {history.length > 0 && (
        <Card>
          <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
            Recent Relationship Audit History
          </h3>
          <div className="mt-3 space-y-2 text-xs">
            {history.map((h) => (
              <div
                key={h.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sand/80 dark:border-slate-800 px-3 py-2"
              >
                <div>
                  <span className="font-medium text-ink dark:text-slate-100">
                    {formatLinkTypeLabel(h.link_type)}
                  </span>{' '}
                  <Badge variant="neutral">{h.matching_method}</Badge>{' '}
                  <span className="text-ink-secondary dark:text-slate-300">
                    {h.previous_status ?? 'none'} → {h.new_status}
                  </span>
                  {h.reason && <div className="mt-0.5 text-ink-muted dark:text-slate-400">{h.reason}</div>}
                </div>
                <span className="text-ink-muted dark:text-slate-400">
                  {new Date(h.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={unlinkCandidate !== null}
        title="Unlink document relationship?"
        description="This clears the active link and records an unlink event in relationship history."
        confirmLabel="Confirm Unlink"
        destructive
        loading={submitting}
        onConfirm={handleManualUnlink}
        onCancel={() => setUnlinkCandidate(null)}
      />
    </div>
  )
}
