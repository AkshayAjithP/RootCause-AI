import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowUpDown, ChevronLeft, ChevronRight, RotateCcw, Search } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { transactionsApi } from '../../lib/transactionsApi'
import type { FinancialDocumentType } from '../../types/imports'
import type { TransactionSummary, VendorSummary } from '../../types/transactions'
import { formatAmount, formatDocTypeLabel } from './transactionFormatters'

const PAGE_SIZE = 25

type SortField = 'document_date' | 'document_number' | 'amount' | 'status'
type SortDir = 'asc' | 'desc'

interface TransactionLedgerPanelProps {
  workspaceId: string
  onSelectTransaction: (docType: FinancialDocumentType, docId: string) => void
}

export function TransactionLedgerPanel({
  workspaceId,
  onSelectTransaction,
}: TransactionLedgerPanelProps) {
  const [documentType, setDocumentType] = useState<FinancialDocumentType | ''>('')
  const [vendorId, setVendorId] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [offset, setOffset] = useState(0)
  const [reloadToken, setReloadToken] = useState(0)
  const [sortField, setSortField] = useState<SortField>('document_date')
  const [sortDir, setSortDir] = useState<SortDir>('desc')

  const [vendors, setVendors] = useState<VendorSummary[]>([])
  const [state, setState] = useState<{
    loadedKey: string | null
    items: TransactionSummary[]
    total: number
    errorMessage: string | null
  }>({
    loadedKey: null,
    items: [],
    total: 0,
    errorMessage: null,
  })

  const seqRef = useRef(0)
  const requestKey = `${workspaceId}|${documentType}|${vendorId}|${search}|${statusFilter}|${dateFrom}|${dateTo}|${offset}|${reloadToken}`
  const isLoading = state.loadedKey !== requestKey

  useEffect(() => {
    const controller = new AbortController()
    transactionsApi
      .listVendors({ limit: 200 }, { signal: controller.signal })
      .then((res) => setVendors(res.items))
      .catch(() => {
        // Non-fatal: vendor filter dropdown simply stays empty
      })
    return () => controller.abort()
  }, [workspaceId])

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()

    transactionsApi
      .listTransactions(
        {
          documentType,
          vendorId: vendorId || undefined,
          search: search || undefined,
          status: statusFilter || undefined,
          dateFrom: dateFrom || undefined,
          dateTo: dateTo || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        { signal: controller.signal },
      )
      .then((res) => {
        if (seq === seqRef.current) {
          setState({
            loadedKey: requestKey,
            items: res.items,
            total: res.total,
            errorMessage: null,
          })
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || seq !== seqRef.current) {
          return
        }
        const message =
          err instanceof ApiClientError
            ? err.message
            : 'Unable to load financial transactions.'
        setState({
          loadedKey: requestKey,
          items: [],
          total: 0,
          errorMessage: message,
        })
      })

    return () => controller.abort()
  }, [
    requestKey,
    documentType,
    vendorId,
    search,
    statusFilter,
    dateFrom,
    dateTo,
    offset,
  ])

  const sortedItems = useMemo(() => {
    const copy = [...state.items]
    copy.sort((a, b) => {
      let cmp: number
      if (sortField === 'document_date') {
        cmp = a.document_date.localeCompare(b.document_date)
      } else if (sortField === 'document_number') {
        cmp = a.document_number.localeCompare(b.document_number)
      } else if (sortField === 'status') {
        cmp = a.status.localeCompare(b.status)
      } else {
        const na = a.amount !== null ? Number(a.amount) : -1
        const nb = b.amount !== null ? Number(b.amount) : -1
        cmp = na - nb
      }
      return sortDir === 'asc' ? cmp : -cmp
    })
    return copy
  }, [state.items, sortField, sortDir])

  function toggleSort(field: SortField) {
    if (sortField === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortField(field)
      setSortDir('asc')
    }
  }

  function resetFilters() {
    setDocumentType('')
    setVendorId('')
    setSearch('')
    setStatusFilter('')
    setDateFrom('')
    setDateTo('')
    setOffset(0)
  }

  return (
    <div className="space-y-4">
      <Card>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div>
            <label
              htmlFor="tx-filter-type"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Document Type
            </label>
            <select
              id="tx-filter-type"
              value={documentType}
              onChange={(e) => {
                setDocumentType(e.target.value as FinancialDocumentType | '')
                setOffset(0)
              }}
              className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            >
              <option value="">All Types</option>
              <option value="purchase_order">Purchase Order</option>
              <option value="goods_receipt">Goods Receipt</option>
              <option value="invoice">Invoice / Credit Note</option>
              <option value="payment">Payment</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="tx-filter-vendor"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Vendor
            </label>
            <select
              id="tx-filter-vendor"
              value={vendorId}
              onChange={(e) => {
                setVendorId(e.target.value)
                setOffset(0)
              }}
              className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            >
              <option value="">All Vendors</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.canonical_name}
                  {v.vendor_code ? ` (${v.vendor_code})` : ''}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="tx-filter-search"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Identifier / Reference
            </label>
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-muted dark:text-slate-400"
                aria-hidden="true"
              />
              <input
                id="tx-filter-search"
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setOffset(0)
                }}
                placeholder="PO, GR, Invoice, Ref..."
                className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 py-2 pl-8 pr-3 text-sm text-ink dark:text-slate-100 placeholder:text-ink-muted dark:text-slate-400 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="tx-filter-status"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Status
            </label>
            <input
              id="tx-filter-status"
              type="text"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value)
                setOffset(0)
              }}
              placeholder="e.g. open, posted"
              className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 placeholder:text-ink-muted dark:text-slate-400 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="tx-filter-from"
              className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
            >
              Date From
            </label>
            <input
              id="tx-filter-from"
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value)
                setOffset(0)
              }}
              className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
            />
          </div>

          <div className="flex items-end gap-2">
            <div className="flex-1">
              <label
                htmlFor="tx-filter-to"
                className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
              >
                Date To
              </label>
              <input
                id="tx-filter-to"
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value)
                  setOffset(0)
                }}
                className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-2 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
              />
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={resetFilters}
              aria-label="Reset transaction filters"
              title="Reset filters"
              className="h-[38px]"
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </Card>

      {isLoading ? (
        <LoadingState title="Loading workspace transactions..." />
      ) : state.errorMessage ? (
        <ErrorState
          description={state.errorMessage}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : sortedItems.length === 0 ? (
        <EmptyState
          title="No transactions found"
          description="No committed financial documents match the current filters in this workspace."
        />
      ) : (
        <Card className="overflow-hidden p-0">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-sand/80 dark:divide-slate-800 text-sm">
              <thead className="bg-surface-alt dark:bg-slate-800">
                <tr>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    Type
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    <button
                      type="button"
                      onClick={() => toggleSort('document_number')}
                      className="inline-flex items-center gap-1 hover:text-ink dark:text-slate-100"
                    >
                      Document #
                      <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    Vendor
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    References
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-ink-secondary dark:text-slate-300">
                    <button
                      type="button"
                      onClick={() => toggleSort('amount')}
                      className="inline-flex items-center gap-1 hover:text-ink dark:text-slate-100"
                    >
                      Amount
                      <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    <button
                      type="button"
                      onClick={() => toggleSort('document_date')}
                      className="inline-flex items-center gap-1 hover:text-ink dark:text-slate-100"
                    >
                      Date
                      <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-ink-secondary dark:text-slate-300">
                    <button
                      type="button"
                      onClick={() => toggleSort('status')}
                      className="inline-flex items-center gap-1 hover:text-ink dark:text-slate-100"
                    >
                      Status
                      <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-ink-secondary dark:text-slate-300">
                    Rev
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sand/80 dark:divide-slate-800 bg-surface dark:bg-slate-900">
                {sortedItems.map((tx) => {
                  const refs = [
                    tx.reference_po ? `PO: ${tx.reference_po}` : null,
                    tx.reference_gr ? `GR: ${tx.reference_gr}` : null,
                    tx.reference_invoice ? `Inv: ${tx.reference_invoice}` : null,
                  ].filter(Boolean)
                  return (
                    <tr
                      key={`${tx.document_type}-${tx.id}`}
                      className="transition-colors hover:bg-surface-alt/60 dark:bg-slate-800/60"
                    >
                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="flex items-center gap-1.5">
                          <Badge variant="neutral">
                            {formatDocTypeLabel(tx.document_type)}
                          </Badge>
                          {tx.document_subtype === 'credit_note' && (
                            <Badge variant="warning">Credit Note</Badge>
                          )}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-medium">
                        <button
                          type="button"
                          onClick={() =>
                            onSelectTransaction(tx.document_type, tx.id)
                          }
                          className="text-accent dark:text-indigo-400 hover:underline focus:outline-none"
                        >
                          {tx.document_number}
                        </button>
                      </td>
                      <td className="px-4 py-3 text-ink dark:text-slate-100">
                        <div>{tx.vendor_name}</div>
                        {tx.vendor_code && (
                          <div className="text-xs text-ink-muted dark:text-slate-400">
                            {tx.vendor_code}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-secondary dark:text-slate-300">
                        {refs.length > 0 ? refs.join(' · ') : '—'}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-ink dark:text-slate-100">
                        {formatAmount(tx.amount, tx.currency)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-ink-secondary dark:text-slate-300">
                        {tx.document_date}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <Badge variant="info">{tx.status}</Badge>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right text-xs text-ink-muted dark:text-slate-400">
                        v{tx.revision_number}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-sand/80 dark:border-slate-800 px-4 py-3 text-xs text-ink-secondary dark:text-slate-300">
            <span>
              Showing {offset + 1}–{Math.min(offset + sortedItems.length, state.total)} of{' '}
              {state.total}
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                Previous
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={offset + PAGE_SIZE >= state.total}
                onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
              >
                Next
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
