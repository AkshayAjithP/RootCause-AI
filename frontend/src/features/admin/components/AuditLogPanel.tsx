import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ChevronLeft, ChevronRight, Search, Shield } from 'lucide-react'
import { Badge } from '../../../components/ui/Badge'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { LoadingState } from '../../../components/ui/LoadingState'
import { ApiClientError } from '../../../lib/apiClient'
import type { AuditLogResponse, PaginatedResponse } from '../../../types/admin'

interface AuditLogPanelProps {
  title: string
  description: string
  emptyDescription: string
  scopeKey: string
  fetcher: (params: {
    event_type?: string
    actor_user_id?: string
    limit: number
    offset: number
    signal?: AbortSignal
  }) => Promise<PaginatedResponse<AuditLogResponse>>
}

const PAGE_SIZE = 10

export function AuditLogPanel({
  title,
  description,
  emptyDescription,
  scopeKey,
  fetcher,
}: AuditLogPanelProps) {
  const [eventType, setEventType] = useState('')
  const [actorUserId, setActorUserId] = useState('')
  const [appliedEventType, setAppliedEventType] = useState('')
  const [appliedActorUserId, setAppliedActorUserId] = useState('')
  const [offset, setOffset] = useState(0)

  const [items, setItems] = useState<AuditLogResponse[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const requestGenRef = useRef(0)

  const loadLogs = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current
      setLoading(true)
      setErrorMessage(null)

      try {
        const result = await fetcher({
          event_type: appliedEventType || undefined,
          actor_user_id: appliedActorUserId || undefined,
          limit: PAGE_SIZE,
          offset,
          signal,
        })
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        setItems(Array.isArray(result.items) ? result.items : [])
        setTotal(typeof result.total === 'number' ? result.total : 0)
      } catch (error) {
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        if (error instanceof ApiClientError && error.code === 'REQUEST_ABORTED') {
          return
        }
        setErrorMessage(
          error instanceof ApiClientError
            ? error.message
            : 'Unable to load audit logs.',
        )
        setItems([])
        setTotal(0)
      } finally {
        if (gen === requestGenRef.current && !signal?.aborted) {
          setLoading(false)
        }
      }
    },
    [fetcher, appliedEventType, appliedActorUserId, offset],
  )

  const [prevScopeKey, setPrevScopeKey] = useState(scopeKey)
  if (prevScopeKey !== scopeKey) {
    setPrevScopeKey(scopeKey)
    setItems([])
    setTotal(0)
    setOffset(0)
  }

  useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadLogs(controller.signal)
      }
      return undefined
    })
    return () => {
      controller.abort()
    }
  }, [loadLogs, scopeKey])

  const handleFilterSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setOffset(0)
    setAppliedEventType(eventType.trim())
    setAppliedActorUserId(actorUserId.trim())
  }

  const handleClearFilters = () => {
    setEventType('')
    setActorUserId('')
    setAppliedEventType('')
    setAppliedActorUserId('')
    setOffset(0)
  }

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="text-base font-semibold text-ink dark:text-slate-100">
              {title}
            </h2>
            <p className="mt-0.5 text-xs text-ink-secondary dark:text-slate-400">
              {description}
            </p>
          </div>

          <form
            onSubmit={handleFilterSubmit}
            className="flex flex-wrap items-center gap-2"
          >
            <input
              type="text"
              aria-label="Filter by event type"
              value={eventType}
              onChange={(event) => setEventType(event.target.value)}
              placeholder="Event type (e.g. auth.login)"
              className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            />
            <input
              type="text"
              aria-label="Filter by actor user ID"
              value={actorUserId}
              onChange={(event) => setActorUserId(event.target.value)}
              placeholder="Actor User UUID"
              className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            />
            <Button type="submit" size="sm" variant="outline">
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              Filter
            </Button>
            {(appliedEventType || appliedActorUserId) && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={handleClearFilters}
              >
                Clear
              </Button>
            )}
          </form>
        </div>
      </CardHeader>

      <CardContent className="p-0">
        {loading ? (
          <LoadingState
            contained={false}
            title="Loading audit logs"
            description="Fetching immutable security events..."
          />
        ) : errorMessage ? (
          <ErrorState
            contained={false}
            title="Unable to load audit logs"
            description={errorMessage}
            onRetry={() => void loadLogs()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            contained={false}
            icon={Shield}
            title="No audit events found"
            description={emptyDescription}
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-sand bg-surface-alt/60 text-[11px] font-semibold tracking-wider text-ink-secondary uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">Event</th>
                    <th className="px-4 py-3">Actor</th>
                    <th className="px-4 py-3">Target</th>
                    <th className="px-4 py-3">Correlation ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                  {items.map((log) => (
                    <tr
                      key={log.id}
                      className="hover:bg-surface-alt/60 dark:hover:bg-slate-800/40"
                    >
                      <td className="px-4 py-3 whitespace-nowrap text-ink-secondary dark:text-slate-400">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant="neutral">{log.event_type}</Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-ink-secondary dark:text-slate-400">
                        {log.actor_user_id ?? 'system'}
                      </td>
                      <td className="px-4 py-3 text-ink dark:text-slate-300">
                        {log.target_type ? (
                          <span>
                            {log.target_type}
                            {log.target_id ? `:${log.target_id}` : ''}
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-ink-secondary dark:text-slate-400">
                        {log.correlation_id ?? '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-sand px-4 py-3 text-xs text-ink-secondary dark:border-slate-800 dark:text-slate-400">
              <span>
                Page {currentPage} of {totalPages} ({total} total)
              </span>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={offset === 0}
                  onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
                >
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={offset + PAGE_SIZE >= total}
                  onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
