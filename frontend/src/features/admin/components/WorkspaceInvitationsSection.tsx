import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { AlertCircle, Mail, Plus, RefreshCw } from 'lucide-react'
import { Badge } from '../../../components/ui/Badge'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { LoadingState } from '../../../components/ui/LoadingState'
import { ApiClientError } from '../../../lib/apiClient'
import {
  createWorkspaceInvitation,
  listWorkspaceInvitations,
  resendWorkspaceInvitation,
  revokeWorkspaceInvitation,
} from '../../../lib/workspaceAdminApi'
import { formatWorkspaceRole } from '../../../components/layout/WorkspaceSwitcher'
import type {
  InvitationStatus,
  WorkspaceInvitationResponse,
} from '../../../types/admin'
import type { WorkspaceRole } from '../../../types/auth'

interface WorkspaceInvitationsSectionProps {
  workspaceId: string
  workspaceName: string
}

function statusBadgeVariant(
  status: InvitationStatus,
): 'success' | 'warning' | 'info' | 'neutral' {
  switch (status) {
    case 'accepted':
      return 'success'
    case 'pending':
      return 'info'
    case 'expired':
      return 'warning'
    case 'revoked':
      return 'neutral'
  }
}

export function WorkspaceInvitationsSection({
  workspaceId,
  workspaceName,
}: WorkspaceInvitationsSectionProps) {
  const [invitations, setInvitations] = useState<WorkspaceInvitationResponse[]>(
    [],
  )
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [email, setEmail] = useState('')
  const [role, setRole] = useState<WorkspaceRole>('analyst')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const [pendingRevoke, setPendingRevoke] =
    useState<WorkspaceInvitationResponse | null>(null)
  const [revoking, setRevoking] = useState(false)

  const requestGenRef = useRef(0)

  const loadInvitations = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current
      const targetWorkspaceId = workspaceId
      setLoading(true)
      setErrorMessage(null)

      try {
        const result = await listWorkspaceInvitations(targetWorkspaceId, signal)
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        setInvitations(Array.isArray(result) ? result : [])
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
            : 'Unable to load workspace invitations.',
        )
      } finally {
        if (gen === requestGenRef.current && !signal?.aborted) {
          setLoading(false)
        }
      }
    },
    [workspaceId],
  )

  const [prevWorkspaceId, setPrevWorkspaceId] = useState(workspaceId)
  if (prevWorkspaceId !== workspaceId) {
    setPrevWorkspaceId(workspaceId)
    setInvitations([])
    setActionError(null)
    setCreateError(null)
    setPendingRevoke(null)
  }

  useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadInvitations(controller.signal)
      }
      return undefined
    })
    return () => {
      controller.abort()
    }
  }, [workspaceId, loadInvitations])

  const handleCreateInvitation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setCreateError(null)
    setActionError(null)
    setCreating(true)

    try {
      const created = await createWorkspaceInvitation(workspaceId, {
        email: email.trim(),
        role,
      })
      setInvitations((prev) => [created, ...prev])
      setEmail('')
      setRole('analyst')
    } catch (error) {
      setCreateError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to create invitation.',
      )
    } finally {
      setCreating(false)
    }
  }

  const handleResend = async (invitation: WorkspaceInvitationResponse) => {
    setActionError(null)
    try {
      const updated = await resendWorkspaceInvitation(workspaceId, invitation.id)
      setInvitations((prev) =>
        prev.map((row) => (row.id === updated.id ? updated : row)),
      )
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to resend invitation.',
      )
    }
  }

  const handleConfirmRevoke = async () => {
    if (!pendingRevoke) {
      return
    }
    setActionError(null)
    setRevoking(true)
    try {
      await revokeWorkspaceInvitation(workspaceId, pendingRevoke.id)
      setPendingRevoke(null)
      await loadInvitations()
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to revoke invitation.',
      )
      setPendingRevoke(null)
    } finally {
      setRevoking(false)
    }
  }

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
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div>
              <h2 className="text-base font-semibold text-ink dark:text-slate-100">
                Workspace Invitations
              </h2>
              <p className="mt-0.5 text-xs text-ink-secondary dark:text-slate-400">
                Invite existing platform accounts to {workspaceName}.
              </p>
            </div>

            <form
              onSubmit={(event) => void handleCreateInvitation(event)}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="email"
                aria-label="Invitation email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="colleague@company.com"
                className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
              <select
                aria-label="Invitation role"
                value={role}
                onChange={(event) => setRole(event.target.value as WorkspaceRole)}
                className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="analyst">Analyst</option>
                <option value="reviewer">Reviewer</option>
                <option value="workspace_admin">Workspace Admin</option>
              </select>
              <Button type="submit" size="sm" disabled={creating}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                {creating ? 'Sending...' : 'Send invite'}
              </Button>
            </form>
          </div>
          {createError && (
            <p role="alert" className="mt-2 text-xs text-rose-600 dark:text-rose-400">
              {createError}
            </p>
          )}
        </CardHeader>

        <CardContent className="p-0">
          {loading ? (
            <LoadingState
              contained={false}
              title="Loading invitations"
              description={`Fetching invitations for ${workspaceName}...`}
            />
          ) : errorMessage ? (
            <ErrorState
              contained={false}
              title="Unable to load invitations"
              description={errorMessage}
              onRetry={() => void loadInvitations()}
            />
          ) : invitations.length === 0 ? (
            <EmptyState
              contained={false}
              icon={Mail}
              title="No invitations yet"
              description="Send an invitation above to add members to this workspace."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-sand bg-surface-alt/60 text-[11px] font-semibold tracking-wider text-ink-secondary uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Invited Email</th>
                    <th className="px-4 py-3">Role</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Expires</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                  {invitations.map((inv) => (
                    <tr
                      key={inv.id}
                      className="hover:bg-surface-alt/60 dark:hover:bg-slate-800/40"
                    >
                      <td className="px-4 py-3 font-medium text-ink dark:text-slate-100">
                        {inv.invited_email}
                      </td>
                      <td className="px-4 py-3 text-ink dark:text-slate-300">
                        {formatWorkspaceRole(inv.role)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={statusBadgeVariant(inv.status)}>
                          {inv.status}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-ink-secondary dark:text-slate-400">
                        {new Date(inv.expires_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          {(inv.status === 'pending' || inv.status === 'expired') && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleResend(inv)}
                            >
                              <RefreshCw className="h-3 w-3" aria-hidden="true" />
                              Resend
                            </Button>
                          )}
                          {inv.status === 'pending' && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => setPendingRevoke(inv)}
                            >
                              Revoke
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={pendingRevoke !== null}
        title="Revoke invitation"
        description={
          pendingRevoke
            ? `Revoke the pending invitation for ${pendingRevoke.invited_email}? The existing token will no longer be usable.`
            : ''
        }
        confirmLabel="Revoke invitation"
        destructive
        loading={revoking}
        onCancel={() => setPendingRevoke(null)}
        onConfirm={handleConfirmRevoke}
      />
    </div>
  )
}
