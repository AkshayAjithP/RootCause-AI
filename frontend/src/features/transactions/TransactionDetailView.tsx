import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ExternalLink } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { transactionsApi } from '../../lib/transactionsApi'
import type { FinancialDocumentType } from '../../types/imports'
import type { TransactionDetail } from '../../types/transactions'
import {
  formatAmount,
  formatDocTypeLabel,
  formatLinkTypeLabel,
  getLinkStatusBadge,
} from './transactionFormatters'

interface TransactionDetailViewProps {
  workspaceId: string
  documentType: FinancialDocumentType
  documentId: string
  onBack: () => void
  onNavigateDocument: (docType: FinancialDocumentType, docId: string) => void
}

export function TransactionDetailView({
  workspaceId,
  documentType,
  documentId,
  onBack,
  onNavigateDocument,
}: TransactionDetailViewProps) {
  const [reloadToken, setReloadToken] = useState(0)
  const [state, setState] = useState<{
    loadedKey: string | null
    detail: TransactionDetail | null
    errorMessage: string | null
  }>({
    loadedKey: null,
    detail: null,
    errorMessage: null,
  })

  const seqRef = useRef(0)
  const requestKey = `${workspaceId}|${documentType}|${documentId}|${reloadToken}`
  const isLoading = state.loadedKey !== requestKey

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()

    transactionsApi
      .getTransactionDetail(documentType, documentId, {
        signal: controller.signal,
      })
      .then((res) => {
        if (seq === seqRef.current) {
          setState({ loadedKey: requestKey, detail: res, errorMessage: null })
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || seq !== seqRef.current) {
          return
        }
        const message =
          err instanceof ApiClientError
            ? err.message
            : 'Unable to load transaction details.'
        setState({ loadedKey: requestKey, detail: null, errorMessage: message })
      })

    return () => controller.abort()
  }, [requestKey, documentType, documentId])

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back to Ledger
        </Button>
      </div>

      {isLoading ? (
        <LoadingState title="Loading transaction detail..." />
      ) : state.errorMessage || !state.detail ? (
        <ErrorState
          description={state.errorMessage ?? 'Transaction not found.'}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : (
        <div className="space-y-6">
          <Card>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <Badge variant="neutral">
                    {formatDocTypeLabel(state.detail.document.document_type)}
                  </Badge>
                  {state.detail.document.document_subtype === 'credit_note' && (
                    <Badge variant="warning">Credit Note</Badge>
                  )}
                  <Badge variant="info">{state.detail.document.status}</Badge>
                  <span className="text-xs text-ink-muted dark:text-slate-400">
                    Revision v{state.detail.document.revision_number}
                  </span>
                </div>
                <h2 className="mt-2 text-xl font-semibold text-ink dark:text-slate-100">
                  {state.detail.document.document_number}
                </h2>
                <p className="mt-1 text-sm text-ink-secondary dark:text-slate-300">
                  Vendor: {state.detail.document.vendor_name}
                  {state.detail.document.vendor_code
                    ? ` (${state.detail.document.vendor_code})`
                    : ''}
                </p>
              </div>
              <div className="text-right">
                <div className="text-xs uppercase tracking-wide text-ink-muted dark:text-slate-400">
                  Amount
                </div>
                <div className="mt-1 font-mono text-2xl font-semibold text-ink dark:text-slate-100">
                  {formatAmount(
                    state.detail.document.amount,
                    state.detail.document.currency,
                  )}
                </div>
                <div className="mt-1 text-xs text-ink-secondary dark:text-slate-300">
                  Document Date: {state.detail.document.document_date}
                </div>
              </div>
            </div>

            <div className="mt-6 grid grid-cols-2 gap-4 border-t border-sand/80 dark:border-slate-800 pt-4 text-sm sm:grid-cols-4">
              {Object.entries(state.detail.header_details).map(([key, val]) => (
                <div key={key}>
                  <div className="text-xs uppercase tracking-wide text-ink-muted dark:text-slate-400">
                    {key.replaceAll('_', ' ')}
                  </div>
                  <div className="mt-0.5 break-all font-medium text-ink dark:text-slate-100">
                    {val === null || val === undefined || val === ''
                      ? '—'
                      : String(val)}
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {state.detail.lines.length > 0 && (
            <Card className="overflow-hidden p-0">
              <div className="border-b border-sand/80 dark:border-slate-800 px-5 py-3">
                <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
                  Document Lines ({state.detail.lines.length})
                </h3>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-sand/80 dark:divide-slate-800 text-sm">
                  <thead className="bg-surface-alt dark:bg-slate-800">
                    <tr>
                      <th className="px-4 py-2.5 text-left font-medium text-ink-secondary dark:text-slate-300">
                        #
                      </th>
                      <th className="px-4 py-2.5 text-left font-medium text-ink-secondary dark:text-slate-300">
                        Item / Description
                      </th>
                      <th className="px-4 py-2.5 text-right font-medium text-ink-secondary dark:text-slate-300">
                        Qty
                      </th>
                      <th className="px-4 py-2.5 text-right font-medium text-ink-secondary dark:text-slate-300">
                        Unit Price
                      </th>
                      <th className="px-4 py-2.5 text-right font-medium text-ink-secondary dark:text-slate-300">
                        Line Total
                      </th>
                      <th className="px-4 py-2.5 text-left font-medium text-ink-secondary dark:text-slate-300">
                        PO Line Ref
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                    {state.detail.lines.map((line) => (
                      <tr key={line.id}>
                        <td className="px-4 py-2.5 text-ink-muted dark:text-slate-400">
                          {line.line_number}
                        </td>
                        <td className="px-4 py-2.5 text-ink dark:text-slate-100">
                          <div>{line.description || line.item_reference || '—'}</div>
                          {line.item_reference && line.description && (
                            <div className="text-xs text-ink-muted dark:text-slate-400">
                              {line.item_reference}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono">
                          {line.quantity ?? '—'}
                          {line.unit_of_measure ? ` ${line.unit_of_measure}` : ''}
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono">
                          {line.unit_price ?? '—'}
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono">
                          {line.line_total ?? '—'}
                        </td>
                        <td className="px-4 py-2.5 text-xs text-ink-secondary dark:text-slate-300">
                          {line.po_line_number_ref !== null
                            ? `Line ${line.po_line_number_ref}`
                            : '—'}
                          {line.purchase_order_line_id ? ' (Linked)' : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {(state.detail.link_states.length > 0 ||
            state.detail.invoice_gr_links.length > 0) && (
            <Card>
              <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
                Document Relationships
              </h3>
              <div className="mt-3 space-y-3">
                {state.detail.link_states.map((ls) => {
                  const badge = getLinkStatusBadge(ls.status)
                  const targetDoc: {
                    type: FinancialDocumentType
                    id: string
                  } | null = ls.target_purchase_order_id
                    ? { type: 'purchase_order', id: ls.target_purchase_order_id }
                    : ls.target_goods_receipt_id
                      ? { type: 'goods_receipt', id: ls.target_goods_receipt_id }
                      : ls.target_invoice_id
                        ? { type: 'invoice', id: ls.target_invoice_id }
                        : null

                  return (
                    <div
                      key={ls.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sand/80 dark:border-slate-800 bg-surface-alt/40 dark:bg-slate-800/40 px-4 py-3 text-sm"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-ink dark:text-slate-100">
                            {formatLinkTypeLabel(ls.link_type)}
                          </span>
                          <Badge variant={badge.variant}>{badge.label}</Badge>
                        </div>
                        <div className="mt-1 text-xs text-ink-secondary dark:text-slate-300">
                          Ref: {ls.external_reference || '—'}
                          {ls.mismatch_reason ? ` · ${ls.mismatch_reason}` : ''}
                        </div>
                      </div>
                      {targetDoc && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            onNavigateDocument(targetDoc.type, targetDoc.id)
                          }
                        >
                          Open Target
                          <ExternalLink className="ml-1.5 h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      )}
                    </div>
                  )
                })}

                {state.detail.invoice_gr_links.length > 0 && (
                  <div className="pt-2">
                    <div className="mb-2 text-xs font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                      Linked Goods Receipts ({state.detail.invoice_gr_links.length})
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {state.detail.invoice_gr_links.map((link) => (
                        <Button
                          key={link.id}
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            onNavigateDocument(
                              'goods_receipt',
                              link.goods_receipt_id,
                            )
                          }
                        >
                          GR {link.goods_receipt_id.slice(0, 8)} ({link.link_source})
                          <ExternalLink className="ml-1.5 h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </Card>
          )}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
                Revision History ({state.detail.revisions.length})
              </h3>
              <div className="mt-3 space-y-2 text-sm">
                {state.detail.revisions.map((rev) => (
                  <div
                    key={rev.id}
                    className="flex items-center justify-between rounded-lg border border-sand/80 dark:border-slate-800 px-3 py-2"
                  >
                    <div>
                      <span className="font-medium text-ink dark:text-slate-100">
                        v{rev.revision_number}
                      </span>{' '}
                      <Badge variant="neutral">{rev.change_type}</Badge>
                    </div>
                    <span className="text-xs text-ink-muted dark:text-slate-400">
                      {new Date(rev.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
                Import Provenance ({state.detail.provenance.length})
              </h3>
              <div className="mt-3 space-y-2 text-sm">
                {state.detail.provenance.map((prov) => (
                  <div
                    key={prov.import_record_id}
                    className="flex items-center justify-between rounded-lg border border-sand/80 dark:border-slate-800 px-3 py-2"
                  >
                    <div>
                      <div className="font-medium text-ink dark:text-slate-100">
                        {prov.original_filename}
                      </div>
                      <div className="text-xs text-ink-muted dark:text-slate-400">
                        Row #{prov.row_number} · Status: {prov.status}
                      </div>
                    </div>
                    <Badge variant="success">{prov.status}</Badge>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          {state.detail.link_history.length > 0 && (
            <Card>
              <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
                Relationship Audit History ({state.detail.link_history.length})
              </h3>
              <div className="mt-3 space-y-2 text-xs">
                {state.detail.link_history.map((h) => (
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
                      {h.reason && (
                        <div className="mt-0.5 text-ink-muted dark:text-slate-400">{h.reason}</div>
                      )}
                    </div>
                    <span className="text-ink-muted dark:text-slate-400">
                      {new Date(h.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
