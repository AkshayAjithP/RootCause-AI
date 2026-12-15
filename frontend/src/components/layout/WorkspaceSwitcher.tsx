import { useEffect, useRef, useState } from 'react'
import { Building2, Check, ChevronDown } from 'lucide-react'
import { useAuth } from '../../hooks/useAuth'
import type { WorkspaceRole } from '../../types/auth'

export function formatWorkspaceRole(role: WorkspaceRole): string {
  switch (role) {
    case 'workspace_admin':
      return 'Workspace Admin'
    case 'analyst':
      return 'Analyst'
    case 'reviewer':
      return 'Reviewer'
  }
}

export function WorkspaceSwitcher() {
  const { user, memberships, activeMembership, selectWorkspace } = useAuth()
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    const handleClickOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  if (!activeMembership) {
    return (
      <div
        className="hidden items-center gap-2 rounded-lg border border-sand bg-surface-alt/70 px-2.5 py-1.5 text-xs text-ink-secondary sm:flex dark:border-slate-800 dark:bg-slate-800/60 dark:text-slate-300"
        data-testid="workspace-status-empty"
      >
        <Building2 className="h-3.5 w-3.5 text-ink-muted dark:text-slate-400" aria-hidden="true" />
        <span>
          {user?.is_super_admin ? 'Platform Admin' : 'No workspace'}
        </span>
      </div>
    )
  }

  const hasMultiple = memberships.length > 1

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => {
          if (hasMultiple) {
            setOpen((prev) => !prev)
          }
        }}
        aria-haspopup={hasMultiple ? 'listbox' : undefined}
        aria-expanded={hasMultiple ? open : undefined}
        aria-label="Active workspace"
        className={`flex items-center gap-2 rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-left text-xs transition-colors focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none dark:border-slate-800 dark:bg-slate-900 dark:focus-visible:ring-indigo-500 ${
          hasMultiple
            ? 'cursor-pointer hover:bg-surface-alt dark:hover:bg-slate-800'
            : 'cursor-default'
        }`}
      >
        <Building2
          className="h-3.5 w-3.5 shrink-0 text-accent dark:text-indigo-400"
          aria-hidden="true"
        />
        <span className="max-w-[140px] truncate font-medium text-ink dark:text-slate-100">
          {activeMembership.workspace_name}
        </span>
        <span className="hidden rounded bg-surface-alt px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary md:inline-block dark:bg-slate-800 dark:text-slate-300">
          {formatWorkspaceRole(activeMembership.role)}
        </span>
        {hasMultiple && (
          <ChevronDown
            className="h-3.5 w-3.5 text-ink-muted dark:text-slate-400"
            aria-hidden="true"
          />
        )}
      </button>

      {hasMultiple && open && (
        <div
          role="listbox"
          aria-label="Select workspace"
          className="absolute right-0 z-50 mt-2 w-64 rounded-xl border border-sand bg-surface p-1.5 shadow-lg dark:border-slate-800 dark:bg-slate-900"
        >
          <p className="px-2.5 py-1.5 text-[11px] font-semibold tracking-wider text-ink-muted uppercase dark:text-slate-500">
            Workspaces
          </p>
          {memberships.map((membership) => {
            const isSelected =
              membership.workspace_id === activeMembership.workspace_id
            return (
              <button
                key={membership.workspace_id}
                type="button"
                role="option"
                aria-selected={isSelected}
                onClick={() => {
                  selectWorkspace(membership.workspace_id)
                  setOpen(false)
                }}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${
                  isSelected
                    ? 'bg-accent/10 text-accent dark:bg-indigo-950/60 dark:text-indigo-300'
                    : 'text-ink hover:bg-surface-alt dark:text-slate-200 dark:hover:bg-slate-800'
                }`}
              >
                <div className="min-w-0 pr-2">
                  <p className="truncate font-medium">
                    {membership.workspace_name}
                  </p>
                  <p className="text-[11px] text-ink-secondary dark:text-slate-400">
                    {formatWorkspaceRole(membership.role)}
                  </p>
                </div>
                {isSelected && (
                  <Check className="h-4 w-4 shrink-0" aria-hidden="true" />
                )}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
