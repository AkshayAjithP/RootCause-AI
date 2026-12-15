import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import {
  AlertCircle,
  Building2,
  ChevronLeft,
  ChevronRight,
  Plus,
} from 'lucide-react'
import { Badge } from '../../../components/ui/Badge'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { LoadingState } from '../../../components/ui/LoadingState'
import {
  createAdminWorkspace,
  listAdminWorkspaces,
  updateAdminWorkspaceStatus,
} from '../../../lib/adminApi'
import { ApiClientError } from '../../../lib/apiClient'
import type { AdminWorkspaceResponse } from '../../../types/admin'

const PAGE_SIZE = 10

export function PlatformWorkspacesSection() {
  const [workspaces, setWorkspaces] = useState<AdminWorkspaceResponse[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'suspended'>('all')
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [showCreateForm, setShowCreateForm] = useState(false)
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const [pendingSuspend, setPendingSuspend] =
    useState<AdminWorkspaceResponse | null>(null)
  const [updatingStatus, setUpdatingStatus] = useState(false)

  const requestGenRef = useRef(0)

  const loadWorkspaces = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current
      setLoading(true)
      setErrorMessage(null)

      try {
        const isActiveParam =
          statusFilter === 'all' ? undefined : statusFilter === 'active'
        const result = await listAdminWorkspaces({
          is_active: isActiveParam,
          limit: PAGE_SIZE,
          offset,
          signal,
        })
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        setWorkspaces(Array.isArray(result.items) ? result.items : [])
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
            : 'Unable to load platform workspaces.',
        )
      } finally {
        if (gen === requestGenRef.current && !signal?.aborted) {
          setLoading(false)
        }
      }
    },
    [statusFilter, offset],
  )

  useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadWorkspaces(controller.signal)
      }
      return undefined
    })
    return () => {
      controller.abort()
    }
  }, [loadWorkspaces])

  const handleCreateWorkspace = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setCreateError(null)
    setActionError(null)
    setCreating(true)

    try {
      await createAdminWorkspace({
        name: name.trim(),
        slug: slug.trim() ? slug.trim() : null,
      })
      setShowCreateForm(false)
      setName('')
      setSlug('')
      setOffset(0)
      await loadWorkspaces()
    } catch (error) {
      setCreateError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to create workspace.',
      )
    } finally {
      setCreating(false)
    }
  }

  const handleToggleStatus = async (
    target: AdminWorkspaceResponse,
    nextActive: boolean,
  ) => {
    setActionError(null)
    setUpdatingStatus(true)
    try {
      const updated = await updateAdminWorkspaceStatus(target.id, nextActive)
      setWorkspaces((prev) =>
        prev.map((row) => (row.id === updated.id ? updated : row)),
      )
      setPendingSuspend(null)
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to update workspace status.',
      )
      setPendingSuspend(null)
    } finally {
      setUpdatingStatus(false)
    }
  }

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div className="space-y-4">
      {actionError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{actionError}</span>
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <h2 className="text-base font-semibold text-ink dark:text-slate-100">
                Platform Workspaces
              </h2>
              <p className="mt-0.5 text-xs text-ink-secondary dark:text-slate-400">
                Create tenant workspaces and manage lifecycle status. Financial
                data remains isolated.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Filter workspaces by status"
                value={statusFilter}
                onChange={(event) => {
                  setOffset(0)
                  setStatusFilter(
                    event.target.value as 'all' | 'active' | 'suspended',
                  )
                }}
                className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="all">All statuses</option>
                <option value="active">Active only</option>
                <option value="suspended">Suspended only</option>
              </select>

              <Button
                size="sm"
                onClick={() => {
                  setCreateError(null)
                  setShowCreateForm((prev) => !prev)
                }}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                {showCreateForm ? 'Close form' : 'Create workspace'}
              </Button>
            </div>
          </div>

          {showCreateForm && (
            <form
              onSubmit={(event) => void handleCreateWorkspace(event)}
              className="mt-4 space-y-4 rounded-xl border border-sand bg-surface-alt/60 p-4 dark:border-slate-800 dark:bg-slate-900/50"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="admin-ws-name"
                    className="block text-xs font-medium text-ink dark:text-slate-300"
                  >
                    Workspace name
                  </label>
                  <input
                    id="admin-ws-name"
                    type="text"
                    required
                    minLength={2}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="Acme Controls"
                    className="mt-1 block w-full rounded-lg border border-sand bg-surface px-3 py-2 text-xs text-ink dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-ws-slug"
                    className="block text-xs font-medium text-ink dark:text-slate-300"
                  >
                    Slug (optional)
                  </label>
                  <input
                    id="admin-ws-slug"
                    type="text"
                    value={slug}
                    onChange={(event) => setSlug(event.target.value)}
                    placeholder="acme-controls"
                    className="mt-1 block w-full rounded-lg border border-sand bg-surface px-3 py-2 text-xs text-ink dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
              </div>

              {createError && (
                <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">
                  {createError}
                </p>
              )}

              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setShowCreateForm(false)}
                >
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={creating}>
                  {creating ? 'Creating...' : 'Create workspace'}
                </Button>
              </div>
            </form>
          )}
        </CardHeader>

        <CardContent className="p-0">
          {loading ? (
            <LoadingState
              contained={false}
              title="Loading workspaces"
              description="Fetching platform workspace metadata..."
            />
          ) : errorMessage ? (
            <ErrorState
              contained={false}
              title="Unable to load workspaces"
              description={errorMessage}
              onRetry={() => void loadWorkspaces()}
            />
          ) : workspaces.length === 0 ? (
            <EmptyState
              contained={false}
              icon={Building2}
              title="No workspaces found"
              description="No workspaces match the selected status filter."
            />
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-sand bg-surface-alt/60 text-[11px] font-semibold tracking-wider text-ink-secondary uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-3">Workspace</th>
                      <th className="px-4 py-3">Slug</th>
                      <th className="px-4 py-3">Active Members</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                    {workspaces.map((ws) => (
                      <tr
                        key={ws.id}
                        className="hover:bg-surface-alt/60 dark:hover:bg-slate-800/40"
                      >
                        <td className="px-4 py-3 font-medium text-ink dark:text-slate-100">
                          {ws.name}
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-ink-secondary dark:text-slate-400">
                          {ws.slug}
                        </td>
                        <td className="px-4 py-3 text-ink dark:text-slate-300">
                          {ws.active_member_count}
                        </td>
                        <td className="px-4 py-3">
                          <Badge variant={ws.is_active ? 'success' : 'warning'}>
                            {ws.is_active ? 'Active' : 'Suspended'}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right">
                          {ws.is_active ? (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => setPendingSuspend(ws)}
                            >
                              Suspend
                            </Button>
                          ) : (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleToggleStatus(ws, true)}
                            >
                              Reactivate
                            </Button>
                          )}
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

      <ConfirmDialog
        open={pendingSuspend !== null}
        title="Suspend workspace"
        description={
          pendingSuspend
            ? `Suspending ${pendingSuspend.name} blocks all member access to this workspace until reactivated.`
            : ''
        }
        confirmLabel="Suspend workspace"
        destructive
        loading={updatingStatus}
        onCancel={() => setPendingSuspend(null)}
        onConfirm={() => {
          if (pendingSuspend) {
            return handleToggleStatus(pendingSuspend, false)
          }
        }}
      />
    </div>
  )
}
