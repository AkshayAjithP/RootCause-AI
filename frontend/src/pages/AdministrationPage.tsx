import { useCallback, useEffect, useMemo, useState } from 'react'
import { Building2, Mail, Settings, Shield, ShieldAlert, Users } from 'lucide-react'
import { PageShell } from '../components/layout/PageShell'
import { AuditLogPanel } from '../features/admin/components/AuditLogPanel'
import { PlatformUsersSection } from '../features/admin/components/PlatformUsersSection'
import { PlatformWorkspacesSection } from '../features/admin/components/PlatformWorkspacesSection'
import { WorkspaceInvitationsSection } from '../features/admin/components/WorkspaceInvitationsSection'
import { WorkspaceMembersSection } from '../features/admin/components/WorkspaceMembersSection'
import { WorkspaceSettingsSection } from '../features/admin/components/WorkspaceSettingsSection'
import { useAuth } from '../hooks/useAuth'
import { listPlatformAuditLogs } from '../lib/adminApi'
import { listWorkspaceAuditLogs } from '../lib/workspaceAdminApi'

type AdminTabId =
  | 'workspace-members'
  | 'workspace-invitations'
  | 'workspace-settings'
  | 'workspace-audit'
  | 'platform-users'
  | 'platform-workspaces'
  | 'platform-audit'

interface AdminTab {
  id: AdminTabId
  label: string
  scope: 'workspace' | 'platform'
  icon: typeof Users
}

export function AdministrationPage() {
  const { user, activeMembership } = useAuth()

  const canManageWorkspace = activeMembership?.role === 'workspace_admin'
  const canManagePlatform = Boolean(user?.is_super_admin)

  const tabs = useMemo<AdminTab[]>(() => {
    const list: AdminTab[] = []
    if (canManageWorkspace) {
      list.push(
        {
          id: 'workspace-members',
          label: 'Members',
          scope: 'workspace',
          icon: Users,
        },
        {
          id: 'workspace-invitations',
          label: 'Invitations',
          scope: 'workspace',
          icon: Mail,
        },
        {
          id: 'workspace-settings',
          label: 'Workspace Settings',
          scope: 'workspace',
          icon: Settings,
        },
        {
          id: 'workspace-audit',
          label: 'Workspace Audit Logs',
          scope: 'workspace',
          icon: Shield,
        },
      )
    }
    if (canManagePlatform) {
      list.push(
        {
          id: 'platform-users',
          label: 'Platform Users',
          scope: 'platform',
          icon: Users,
        },
        {
          id: 'platform-workspaces',
          label: 'Platform Workspaces',
          scope: 'platform',
          icon: Building2,
        },
        {
          id: 'platform-audit',
          label: 'Platform Audit Logs',
          scope: 'platform',
          icon: Shield,
        },
      )
    }
    return list
  }, [canManageWorkspace, canManagePlatform])

  const [activeTab, setActiveTab] = useState<AdminTabId>(
    () => tabs[0]?.id ?? 'platform-users',
  )
  const resolvedActiveTab: AdminTabId = tabs.some((tab) => tab.id === activeTab)
    ? activeTab
    : (tabs[0]?.id ?? 'platform-users')

  useEffect(() => {
    document.title = 'Administration | RootCause AI'
  }, [])

  const activeWorkspaceId = activeMembership?.workspace_id ?? ''
  const workspaceAuditFetcher = useCallback(
    (params: {
      event_type?: string
      actor_user_id?: string
      limit: number
      offset: number
      signal?: AbortSignal
    }) => listWorkspaceAuditLogs(activeWorkspaceId, params),
    [activeWorkspaceId],
  )

  if (tabs.length === 0) {
    return (
      <PageShell
        title="Administration"
        description="Platform and workspace administration."
      >
        <div className="rounded-xl border border-sand bg-surface p-6 text-center dark:border-slate-800 dark:bg-slate-900">
          <ShieldAlert
            className="mx-auto h-8 w-8 text-rose-500"
            aria-hidden="true"
          />
          <p className="mt-3 text-sm font-medium text-ink dark:text-slate-100">
            Administration access required
          </p>
        </div>
      </PageShell>
    )
  }

  return (
    <PageShell
      title="Administration"
      description={
        canManagePlatform && !canManageWorkspace
          ? 'Manage platform users, tenant workspaces, and platform-level security audit events.'
          : canManageWorkspace && !canManagePlatform
            ? `Manage members, invitations, settings, and security audit logs for ${activeMembership.workspace_name}.`
            : 'Manage workspace administration and platform-level governance.'
      }
    >
      <div className="space-y-6">
        <div
          role="tablist"
          aria-label="Administration sections"
          className="flex flex-wrap gap-2 border-b border-sand pb-3 dark:border-slate-800"
        >
          {tabs.map((tab) => {
            const Icon = tab.icon
            const isSelected = tab.id === resolvedActiveTab
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition-colors focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none ${
                  isSelected
                    ? 'bg-accent text-white shadow-xs dark:bg-indigo-500'
                    : 'border border-sand bg-surface text-ink hover:bg-surface-alt dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            )
          })}
        </div>

        {resolvedActiveTab === 'workspace-members' && activeMembership && (
          <WorkspaceMembersSection
            workspaceId={activeMembership.workspace_id}
            workspaceName={activeMembership.workspace_name}
          />
        )}

        {resolvedActiveTab === 'workspace-invitations' && activeMembership && (
          <WorkspaceInvitationsSection
            workspaceId={activeMembership.workspace_id}
            workspaceName={activeMembership.workspace_name}
          />
        )}

        {resolvedActiveTab === 'workspace-settings' && activeMembership && (
          <WorkspaceSettingsSection workspace={activeMembership} />
        )}

        {resolvedActiveTab === 'workspace-audit' && activeMembership && (
          <AuditLogPanel
            title="Workspace Audit Logs"
            description={`Security audit events scoped strictly to ${activeMembership.workspace_name}.`}
            emptyDescription="No workspace security audit events match the current filters."
            scopeKey={activeMembership.workspace_id}
            fetcher={workspaceAuditFetcher}
          />
        )}

        {resolvedActiveTab === 'platform-users' && canManagePlatform && (
          <PlatformUsersSection />
        )}

        {resolvedActiveTab === 'platform-workspaces' && canManagePlatform && (
          <PlatformWorkspacesSection />
        )}

        {resolvedActiveTab === 'platform-audit' && canManagePlatform && (
          <AuditLogPanel
            title="Platform Audit Logs"
            description="Platform-level security audit events only (workspace_id IS NULL)."
            emptyDescription="No platform-level audit events match the current filters."
            scopeKey="platform"
            fetcher={listPlatformAuditLogs}
          />
        )}
      </div>
    </PageShell>
  )
}
