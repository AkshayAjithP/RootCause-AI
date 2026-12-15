import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, Users } from 'lucide-react'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { LoadingState } from '../../../components/ui/LoadingState'
import { ApiClientError } from '../../../lib/apiClient'
import {
  listWorkspaceMembers,
  removeWorkspaceMember,
  updateWorkspaceMemberRole,
} from '../../../lib/workspaceAdminApi'
import type { WorkspaceMemberResponse } from '../../../types/admin'
import type { WorkspaceRole } from '../../../types/auth'

interface WorkspaceMembersSectionProps {
  workspaceId: string
  workspaceName: string
}

export function WorkspaceMembersSection({
  workspaceId,
  workspaceName,
}: WorkspaceMembersSectionProps) {
  const [members, setMembers] = useState<WorkspaceMemberResponse[]>([])
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [pendingRemoval, setPendingRemoval] =
    useState<WorkspaceMemberResponse | null>(null)
  const [removing, setRemoving] = useState(false)

  const requestGenRef = useRef(0)

  const loadMembers = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current
      const targetWorkspaceId = workspaceId
      setLoading(true)
      setErrorMessage(null)

      try {
        const result = await listWorkspaceMembers(targetWorkspaceId, signal)
        if (gen !== requestGenRef.current || signal?.aborted) {
          return
        }
        setMembers(Array.isArray(result) ? result : [])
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
            : 'Unable to load workspace members.',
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
    setMembers([])
    setActionError(null)
    setPendingRemoval(null)
  }

  useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadMembers(controller.signal)
      }
      return undefined
    })
    return () => {
      controller.abort()
    }
  }, [workspaceId, loadMembers])

  const handleRoleChange = async (
    member: WorkspaceMemberResponse,
    nextRole: WorkspaceRole,
  ) => {
    if (nextRole === member.role) {
      return
    }
    setActionError(null)
    try {
      const updated = await updateWorkspaceMemberRole(
        workspaceId,
        member.id,
        nextRole,
      )
      setMembers((prev) =>
        prev.map((row) => (row.id === updated.id ? updated : row)),
      )
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to update member role.',
      )
    }
  }

  const handleConfirmRemove = async () => {
    if (!pendingRemoval) {
      return
    }
    setActionError(null)
    setRemoving(true)
    try {
      await removeWorkspaceMember(workspaceId, pendingRemoval.id)
      setMembers((prev) => prev.filter((row) => row.id !== pendingRemoval.id))
      setPendingRemoval(null)
    } catch (error) {
      setActionError(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to remove workspace member.',
      )
      setPendingRemoval(null)
    } finally {
      setRemoving(false)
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
          <h2 className="text-base font-semibold text-ink dark:text-slate-100">
            Workspace Members
          </h2>
          <p className="mt-0.5 text-xs text-ink-secondary dark:text-slate-400">
            Active members of {workspaceName}. At least one active Workspace
            Admin must remain.
          </p>
        </CardHeader>

        <CardContent className="p-0">
          {loading ? (
            <LoadingState
              contained={false}
              title="Loading workspace members"
              description={`Fetching members for ${workspaceName}...`}
            />
          ) : errorMessage ? (
            <ErrorState
              contained={false}
              title="Unable to load workspace members"
              description={errorMessage}
              onRetry={() => void loadMembers()}
            />
          ) : members.length === 0 ? (
            <EmptyState
              contained={false}
              icon={Users}
              title="No active members"
              description="Invite collaborators to join this workspace."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-sand bg-surface-alt/60 text-[11px] font-semibold tracking-wider text-ink-secondary uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Member</th>
                    <th className="px-4 py-3">Email</th>
                    <th className="px-4 py-3">Workspace Role</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-sand/80 dark:divide-slate-800">
                  {members.map((member) => (
                    <tr
                      key={member.id}
                      className="hover:bg-surface-alt/60 dark:hover:bg-slate-800/40"
                    >
                      <td className="px-4 py-3">
                        <p className="font-medium text-ink dark:text-slate-100">
                          {member.full_name}
                        </p>
                        <p className="text-[11px] text-ink-secondary dark:text-slate-400">
                          @{member.username}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-ink-secondary dark:text-slate-300">
                        {member.email}
                      </td>
                      <td className="px-4 py-3">
                        <select
                          aria-label={`Role for ${member.full_name}`}
                          value={member.role}
                          onChange={(event) =>
                            void handleRoleChange(
                              member,
                              event.target.value as WorkspaceRole,
                            )
                          }
                          className="h-8 rounded-lg border border-sand bg-surface px-2.5 text-xs text-slate-800 focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                        >
                          <option value="workspace_admin">Workspace Admin</option>
                          <option value="analyst">Analyst</option>
                          <option value="reviewer">Reviewer</option>
                        </select>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setPendingRemoval(member)}
                        >
                          Remove
                        </Button>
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
        open={pendingRemoval !== null}
        title="Remove workspace member"
        description={
          pendingRemoval
            ? `Remove ${pendingRemoval.full_name} (@${pendingRemoval.username}) from ${workspaceName}? They will lose access to this workspace immediately.`
            : ''
        }
        confirmLabel="Remove member"
        destructive
        loading={removing}
        onCancel={() => setPendingRemoval(null)}
        onConfirm={handleConfirmRemove}
      />
    </div>
  )
}
