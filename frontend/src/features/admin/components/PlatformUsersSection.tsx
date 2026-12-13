import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  KeyRound,
  Plus,
  Search,
  Shield,
  Users,
  X,
} from 'lucide-react'
import { Badge } from '../../../components/ui/Badge'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { LoadingState } from '../../../components/ui/LoadingState'
import { useAuth } from '../../../hooks/useAuth'
import {
  createAdminUser,
  listAdminUsers,
  listAdminWorkspaces,
  updateAdminUserStatus,
} from '../../../lib/adminApi'
import { ApiClientError } from '../../../lib/apiClient'
import type {
  AdminUserResponse,
  AdminWorkspaceResponse,
} from '../../../types/admin'
import type { WorkspaceRole } from '../../../types/auth'

const PAGE_SIZE = 10

export function PlatformUsersSection() {
  const { user: currentUser } = useAuth()

  const [users, setUsers] = useState<AdminUserResponse[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [searchInput, setSearchInput] = useState('')
  const [appliedSearch, setAppliedSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all')
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Transient in-memory temporary password only; cleared on dismiss or unmount.
  const [generatedPassword, setGeneratedPassword] = useState<string | null>(null)
  const [createdUsername, setCreatedUsername] = useState<string | null>(null)
  const [copiedPassword, setCopiedPassword] = useState(false)

  // Create user form state
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [workspaces, setWorkspaces] = useState<AdminWorkspaceResponse[]>([])
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [fullName, setFullName] = useState('')
  const [initialPassword, setInitialPassword] = useState('')
  const [isSuperAdmin, setIsSuperAdmin] = useState(false)
  const [workspaceId, setWorkspaceId] = useState('')
  const [workspaceRole, setWorkspaceRole] = useState<WorkspaceRole>('analyst')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  // Confirm deactivation dialog
  const [pendingToggleUser, setPendingToggleUser] =
    useState<AdminUserResponse | null>(null)
  const [togglingStatus, setTogglingStatus] = useState(false)

  const requestGenRef = useRef(0)

  useEffect(() => {
    return () => {
      setGeneratedPassword(null)
    }
  }, [])

  const loadUsers = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current
      setLoading(true)
      setErrorMessage(null)

      try {
        const isActiveParam =
          statusFilter === 'all' ? undefined : statusFilter === 'active'
        const result = await listAdminUsers({
          is_active: isActiveParam,
          search: appliedSearch || undefined,
          limit: PAGE_SIZE,
          offset,
          signal,
        })
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        setUsers(Array.isArray(result.items) ? result.items : [])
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
            : 'Unable to load platform users.',
        )
      } finally {
        if (gen === requestGenRef.current && !signal?.aborted) {
          setLoading(false)
        }
      }
    },
    [appliedSearch, statusFilter, offset],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadUsers(controller.signal)
    return () => {
      controller.abort()
    }
  }, [loadUsers])

  useEffect(() => {
    if (!showCreateForm) {
      return
    }
    const controller = new AbortController()
    void listAdminWorkspaces({
      is_active: true,
      limit: 100,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) {
          setWorkspaces(res.items)
        }
      })
      .catch(() => {
        // Optional workspace assignment dropdown; errors handled on submit.
      })
    return () => {
      controller.abort()
    }
  }, [showCreateForm])

  const handleSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setOffset(0)
    setAppliedSearch(searchInput.trim())
  }

  const handleCreateUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setCreateError(null)
    setActionError(null)

    if (initialPassword && initialPassword.length < 10) {
      setCreateError('Initial password must be at least 10 characters if provided.')
      return
    }

    setCreating(true)
    try {
      const created = await createAdminUser({
        username: username.trim(),
        email: email.trim(),
        full_name: fullName.trim(),
        initial_password: initialPassword ? initialPassword : null,
        is_super_admin: isSuperAdmin,
        workspace_id: workspaceId || null,
        workspace_role: workspaceId ? workspaceRole : null,
      })

      setGeneratedPassword(created.temporary_password)
      setCreatedUsername(created.user.username)
      setCopiedPassword(false)
      setShowCreateForm(false)
      setUsername('')
      setEmail('')
      setFullName('')
      setInitialPassword('')
      setIsSuperAdmin(false)
      setWorkspaceId('')
      setWorkspaceRole('analyst')
      setOffset(0)
      await loadUsers()
    } catch (error) {
      setCreateError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to create user account.',
      )
    } finally {
      setCreating(false)
    }
  }

  const handleToggleUserStatus = async (
    targetUser: AdminUserResponse,
    nextActive: boolean,
  ) => {
    setActionError(null)
    setTogglingStatus(true)
    try {
      const updated = await updateAdminUserStatus(targetUser.id, nextActive)
      setUsers((prev) =>
        prev.map((row) => (row.id === updated.id ? updated : row)),
      )
      setPendingToggleUser(null)
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to update user status.',
      )
      setPendingToggleUser(null)
    } finally {
      setTogglingStatus(false)
    }
  }

  const handleCopyPassword = async () => {
    if (!generatedPassword || !navigator.clipboard) {
      return
    }
    try {
      await navigator.clipboard.writeText(generatedPassword)
      setCopiedPassword(true)
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div className="space-y-4">
      {generatedPassword && (
        <div
          role="status"
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-2.5">
              <KeyRound className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">
                  One-time temporary password for {createdUsername}
                </p>
                <p className="mt-1 text-xs opacity-90">
                  Copy this password now. It is stored only in memory and will
                  not be shown again.
                </p>
                <code
                  data-testid="temporary-password-value"
                  className="mt-2 inline-block rounded-md bg-white px-2.5 py-1 font-mono text-xs font-semibold text-slate-900 dark:bg-slate-900 dark:text-slate-100"
                >
                  {generatedPassword}
                </code>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="outline" onClick={() => void handleCopyPassword()}>
                {copiedPassword ? (
                  <>
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    Copy
                  </>
                )}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                aria-label="Dismiss temporary password"
                onClick={() => {
                  setGeneratedPassword(null)
                  setCreatedUsername(null)
                }}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      )}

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
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Platform Users
              </h2>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                Provision invite-only accounts, assign initial workspaces, and
                manage account status.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <form onSubmit={handleSearchSubmit} className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label="Search users"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search username, email, name"
                  className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                />
                <Button type="submit" size="sm" variant="outline">
                  <Search className="h-3.5 w-3.5" aria-hidden="true" />
                  Search
                </Button>
              </form>

              <select
                aria-label="Filter users by status"
                value={statusFilter}
                onChange={(event) => {
                  setOffset(0)
                  setStatusFilter(
                    event.target.value as 'all' | 'active' | 'inactive',
                  )
                }}
                className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-700 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="all">All statuses</option>
                <option value="active">Active only</option>
                <option value="inactive">Inactive only</option>
              </select>

              <Button
                size="sm"
                onClick={() => {
                  setCreateError(null)
                  setShowCreateForm((prev) => !prev)
                }}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                {showCreateForm ? 'Close form' : 'Create user'}
              </Button>
            </div>
          </div>

          {showCreateForm && (
            <form
              onSubmit={(event) => void handleCreateUser(event)}
              className="mt-4 space-y-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-900/50"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <label
                    htmlFor="admin-create-username"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Username
                  </label>
                  <input
                    id="admin-create-username"
                    type="text"
                    required
                    minLength={3}
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-create-email"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Email
                  </label>
                  <input
                    id="admin-create-email"
                    type="email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-create-fullname"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Full name
                  </label>
                  <input
                    id="admin-create-fullname"
                    type="text"
                    required
                    value={fullName}
                    onChange={(event) => setFullName(event.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-create-password"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Initial password (optional)
                  </label>
                  <input
                    id="admin-create-password"
                    type="password"
                    value={initialPassword}
                    onChange={(event) => setInitialPassword(event.target.value)}
                    placeholder="Leave blank to auto-generate"
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-create-workspace"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    Initial workspace (optional)
                  </label>
                  <select
                    id="admin-create-workspace"
                    value={workspaceId}
                    onChange={(event) => setWorkspaceId(event.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  >
                    <option value="">No initial workspace</option>
                    {workspaces.map((ws) => (
                      <option key={ws.id} value={ws.id}>
                        {ws.name} ({ws.slug})
                      </option>
                    ))}
                  </select>
                </div>
                {workspaceId && (
                  <div>
                    <label
                      htmlFor="admin-create-workspace-role"
                      className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                    >
                      Workspace role
                    </label>
                    <select
                      id="admin-create-workspace-role"
                      value={workspaceRole}
                      onChange={(event) =>
                        setWorkspaceRole(event.target.value as WorkspaceRole)
                      }
                      className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                    >
                      <option value="analyst">Analyst</option>
                      <option value="reviewer">Reviewer</option>
                      <option value="workspace_admin">Workspace Admin</option>
                    </select>
                  </div>
                )}
              </div>

              <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 dark:text-slate-300">
                <input
                  type="checkbox"
                  checked={isSuperAdmin}
                  onChange={(event) => setIsSuperAdmin(event.target.checked)}
                  className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                />
                Grant platform Super Admin privileges
              </label>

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
                  {creating ? 'Creating...' : 'Create user account'}
                </Button>
              </div>
            </form>
          )}
        </CardHeader>

        <CardContent className="p-0">
          {loading ? (
            <LoadingState
              contained={false}
              title="Loading platform users"
              description="Fetching user accounts..."
            />
          ) : errorMessage ? (
            <ErrorState
              contained={false}
              title="Unable to load platform users"
              description={errorMessage}
              onRetry={() => void loadUsers()}
            />
          ) : users.length === 0 ? (
            <EmptyState
              contained={false}
              icon={Users}
              title="No users found"
              description="No platform user accounts match the current filters."
            />
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-3">User</th>
                      <th className="px-4 py-3">Email</th>
                      <th className="px-4 py-3">Platform Role</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/80 dark:divide-slate-800">
                    {users.map((row) => {
                      const isSelf = row.id === currentUser?.id
                      return (
                        <tr
                          key={row.id}
                          className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40"
                        >
                          <td className="px-4 py-3">
                            <p className="font-medium text-slate-900 dark:text-slate-100">
                              {row.full_name}
                            </p>
                            <p className="text-[11px] text-slate-500 dark:text-slate-400">
                              @{row.username}
                            </p>
                          </td>
                          <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                            {row.email}
                          </td>
                          <td className="px-4 py-3">
                            {row.is_super_admin ? (
                              <Badge variant="info" className="gap-1">
                                <Shield className="h-3 w-3" aria-hidden="true" />
                                Super Admin
                              </Badge>
                            ) : (
                              <Badge variant="neutral">Standard User</Badge>
                            )}
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge variant={row.is_active ? 'success' : 'warning'}>
                                {row.is_active ? 'Active' : 'Inactive'}
                              </Badge>
                              {row.must_change_password && (
                                <Badge variant="neutral">Password Reset Req.</Badge>
                              )}
                            </div>
                          </td>
                          <td className="px-4 py-3 text-right">
                            {row.is_active ? (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isSelf}
                                title={
                                  isSelf
                                    ? 'You cannot deactivate your own account.'
                                    : undefined
                                }
                                onClick={() => setPendingToggleUser(row)}
                              >
                                {isSelf ? 'Current user' : 'Deactivate'}
                              </Button>
                            ) : (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleToggleUserStatus(row, true)}
                              >
                                Activate
                              </Button>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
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
        open={pendingToggleUser !== null}
        title="Deactivate user account"
        description={
          pendingToggleUser
            ? `Deactivating ${pendingToggleUser.full_name} (@${pendingToggleUser.username}) immediately revokes all active sessions and prevents sign-in.`
            : ''
        }
        confirmLabel="Deactivate user"
        destructive
        loading={togglingStatus}
        onCancel={() => setPendingToggleUser(null)}
        onConfirm={() => {
          if (pendingToggleUser) {
            return handleToggleUserStatus(pendingToggleUser, false)
          }
        }}
      />
    </div>
  )
}
