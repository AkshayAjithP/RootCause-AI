import { useState, type FormEvent } from 'react'
import { AlertCircle, CheckCircle2 } from 'lucide-react'
import { Button } from '../../../components/ui/Button'
import { Card, CardContent, CardHeader } from '../../../components/ui/Card'
import { ApiClientError } from '../../../lib/apiClient'
import { updateWorkspaceName } from '../../../lib/workspaceAdminApi'
import type { MembershipSummary } from '../../../types/auth'

interface WorkspaceSettingsSectionProps {
  workspace: MembershipSummary
}

export function WorkspaceSettingsSection({
  workspace,
}: WorkspaceSettingsSectionProps) {
  const [name, setName] = useState(workspace.workspace_name)
  const [saving, setSaving] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  const [prevWorkspaceKey, setPrevWorkspaceKey] = useState(
    `${workspace.workspace_id}:${workspace.workspace_name}`,
  )
  const currentWorkspaceKey = `${workspace.workspace_id}:${workspace.workspace_name}`
  if (prevWorkspaceKey !== currentWorkspaceKey) {
    setPrevWorkspaceKey(currentWorkspaceKey)
    setName(workspace.workspace_name)
    setErrorMessage(null)
    setSuccessMessage(null)
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = name.trim()
    if (trimmed.length < 2) {
      setErrorMessage('Workspace name must be at least 2 characters.')
      setSuccessMessage(null)
      return
    }

    setSaving(true)
    setErrorMessage(null)
    setSuccessMessage(null)

    try {
      const updated = await updateWorkspaceName(workspace.workspace_id, trimmed)
      setName(updated.name)
      setSuccessMessage(`Workspace renamed to "${updated.name}".`)
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError
          ? error.message
          : 'Unable to update workspace settings.',
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <h2 className="text-base font-semibold text-ink dark:text-slate-100">
          Workspace Settings
        </h2>
        <p className="mt-0.5 text-xs text-ink-secondary dark:text-slate-400">
          Manage metadata for {workspace.workspace_name}.
        </p>
      </CardHeader>
      <CardContent>
        <form
          onSubmit={(event) => void handleSubmit(event)}
          className="max-w-lg space-y-4"
        >
          <div>
            <label
              htmlFor="workspace-settings-name"
              className="block text-xs font-medium text-ink dark:text-slate-300"
            >
              Workspace name
            </label>
            <input
              id="workspace-settings-name"
              type="text"
              required
              minLength={2}
              maxLength={150}
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="mt-1.5 block w-full rounded-lg border border-sand bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            />
          </div>

          <div>
            <span className="block text-xs font-medium text-ink dark:text-slate-300">
              Workspace slug
            </span>
            <p className="mt-1 font-mono text-xs text-ink-secondary dark:text-slate-400">
              {workspace.workspace_slug}
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          )}

          {successMessage && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
            >
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{successMessage}</span>
            </div>
          )}

          <Button type="submit" size="sm" disabled={saving}>
            {saving ? 'Saving...' : 'Save workspace name'}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
