import { useEffect, useRef, useState } from 'react'
import { Plus, Search } from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { transactionsApi } from '../../lib/transactionsApi'
import type { VendorDetail, VendorSummary } from '../../types/transactions'

interface VendorsPanelProps {
  workspaceId: string
  canMutate: boolean
}

export function VendorsPanel({ workspaceId, canMutate }: VendorsPanelProps) {
  const [search, setSearch] = useState('')
  const [reloadToken, setReloadToken] = useState(0)
  const [selectedVendorId, setSelectedVendorId] = useState<string | null>(null)
  const [detail, setDetail] = useState<VendorDetail | null>(null)
  const [aliasInput, setAliasInput] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error'
    message: string
  } | null>(null)

  const [state, setState] = useState<{
    loadedKey: string | null
    items: VendorSummary[]
    total: number
    errorMessage: string | null
  }>({
    loadedKey: null,
    items: [],
    total: 0,
    errorMessage: null,
  })

  const seqRef = useRef(0)
  const requestKey = `${workspaceId}|${search}|${reloadToken}`
  const isLoading = state.loadedKey !== requestKey

  useEffect(() => {
    const seq = ++seqRef.current
    const controller = new AbortController()
    transactionsApi
      .listVendors({ search, limit: 100, offset: 0 }, { signal: controller.signal })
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
        if (controller.signal.aborted || seq !== seqRef.current) return
        setState({
          loadedKey: requestKey,
          items: [],
          total: 0,
          errorMessage:
            err instanceof ApiClientError ? err.message : 'Unable to load vendors.',
        })
      })
    return () => controller.abort()
  }, [requestKey, search])

  useEffect(() => {
    if (!selectedVendorId) {
      return
    }
    const controller = new AbortController()
    transactionsApi
      .getVendorDetail(selectedVendorId, { signal: controller.signal })
      .then((res) => setDetail(res))
      .catch(() => setDetail(null))
    return () => controller.abort()
  }, [selectedVendorId, reloadToken])

  async function handleAddAlias(e: React.FormEvent) {
    e.preventDefault()
    if (!detail || !aliasInput.trim() || submitting) return
    setSubmitting(true)
    setFeedback(null)
    try {
      await transactionsApi.createVendorAlias(detail.id, aliasInput.trim())
      setAliasInput('')
      setFeedback({ type: 'success', message: 'Confirmed vendor alias added.' })
      setReloadToken((t) => t + 1)
    } catch (err) {
      setFeedback({
        type: 'error',
        message:
          err instanceof ApiClientError ? err.message : 'Unable to add vendor alias.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <div className="relative max-w-sm">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-muted dark:text-slate-400"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search vendors by name or code..."
            aria-label="Search vendors"
            className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 py-2 pl-8 pr-3 text-sm text-ink dark:text-slate-100 placeholder:text-ink-muted dark:text-slate-400 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
          />
        </div>
      </Card>

      {isLoading ? (
        <LoadingState title="Loading workspace vendors..." />
      ) : state.errorMessage ? (
        <ErrorState
          description={state.errorMessage}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : state.items.length === 0 ? (
        <EmptyState
          title="No vendors yet"
          description="Vendors are created automatically when unambiguous financial imports are committed."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-5">
            {state.items.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => setSelectedVendorId(v.id)}
                className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                  v.id === selectedVendorId
                    ? 'border-accent dark:border-indigo-400 bg-surface-alt dark:bg-slate-800'
                    : 'border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 hover:bg-surface-alt/60 dark:bg-slate-800/60'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-ink dark:text-slate-100">
                    {v.canonical_name}
                  </span>
                  <Badge variant={v.is_active ? 'success' : 'neutral'}>
                    {v.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </div>
                {v.vendor_code && (
                  <div className="mt-0.5 text-xs text-ink-muted dark:text-slate-400">
                    Code: {v.vendor_code}
                  </div>
                )}
              </button>
            ))}
          </div>

          <div className="lg:col-span-7">
            {!detail ? (
              <Card>
                <p className="text-sm text-ink-secondary dark:text-slate-300">
                  Select a vendor to inspect confirmed aliases.
                </p>
              </Card>
            ) : (
              <Card className="space-y-4">
                <div>
                  <h3 className="text-base font-semibold text-ink dark:text-slate-100">
                    {detail.canonical_name}
                  </h3>
                  <p className="text-xs text-ink-muted dark:text-slate-400">
                    Normalized: {detail.normalized_name}
                    {detail.vendor_code ? ` · Code: ${detail.vendor_code}` : ''}
                  </p>
                </div>

                {feedback && (
                  <div
                    role="status"
                    className={`rounded-lg border px-3 py-2 text-xs ${
                      feedback.type === 'success'
                        ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
                        : 'border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200'
                    }`}
                  >
                    {feedback.message}
                  </div>
                )}

                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-muted dark:text-slate-400">
                    Confirmed Aliases ({detail.aliases.length})
                  </h4>
                  {detail.aliases.length === 0 ? (
                    <p className="mt-1 text-xs text-ink-secondary dark:text-slate-300">
                      No confirmed aliases registered for this vendor.
                    </p>
                  ) : (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {detail.aliases.map((a) => (
                        <Badge key={a.id} variant="neutral">
                          {a.alias_name}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>

                {canMutate && (
                  <form
                    onSubmit={handleAddAlias}
                    className="flex flex-wrap items-end gap-2 border-t border-sand/80 dark:border-slate-800 pt-3"
                  >
                    <div className="flex-1">
                      <label
                        htmlFor="vendor-new-alias"
                        className="mb-1 block text-xs font-medium text-ink-secondary dark:text-slate-300"
                      >
                        Add Confirmed Alias
                      </label>
                      <input
                        id="vendor-new-alias"
                        type="text"
                        value={aliasInput}
                        onChange={(e) => setAliasInput(e.target.value)}
                        placeholder="e.g. Acme Supplies LLC"
                        className="w-full rounded-lg border border-sand dark:border-slate-700 bg-surface dark:bg-slate-900 px-3 py-1.5 text-sm text-ink dark:text-slate-100 focus:border-accent dark:focus:border-indigo-400 focus:outline-none"
                      />
                    </div>
                    <Button
                      type="submit"
                      variant="primary"
                      size="sm"
                      disabled={submitting || !aliasInput.trim()}
                    >
                      <Plus className="mr-1 h-4 w-4" aria-hidden="true" />
                      Add Alias
                    </Button>
                  </form>
                )}
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
