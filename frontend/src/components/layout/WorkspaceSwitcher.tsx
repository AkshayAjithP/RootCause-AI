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
        className="hidden items-center gap-2 rounded-lg border border-slate-200/80 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600 sm:flex dark:border-slate-800 dark:bg-slate-800/60 dark:text-slate-300"
        data-testid="workspace-status-empty"
      >
        <Building2 className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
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
        className={`flex items-center gap-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-left text-xs transition-colors focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:outline-none dark:border-slate-800 dark:bg-slate-900 ${
          hasMultiple
            ? 'cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800'
            : 'cursor-default'
        }`}
      >
        <Building2
          className="h-3.5 w-3.5 shrink-0 text-indigo-600 dark:text-indigo-400"
          aria-hidden="true"
        />
        <span className="max-w-[140px] truncate font-medium text-slate-900 dark:text-slate-100">
          {activeMembership.workspace_name}
        </span>
        <span className="hidden rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 md:inline-block dark:bg-slate-800 dark:text-slate-300">
          {formatWorkspaceRole(activeMembership.role)}
        </span>
        {hasMultiple && (
          <ChevronDown
            className="h-3.5 w-3.5 text-slate-400"
            aria-hidden="true"
          />
        )}
      </button>

      {hasMultiple && open && (
        <div
          role="listbox"
          aria-label="Select workspace"
          className="absolute right-0 z-50 mt-2 w-64 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg dark:border-slate-800 dark:bg-slate-900"
        >
          <p className="px-2.5 py-1.5 text-[11px] font-semibold tracking-wider text-slate-400 uppercase dark:text-slate-500">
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
                    ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300'
                    : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
                }`}
              >
                <div className="min-w-0 pr-2">
                  <p className="truncate font-medium">
                    {membership.workspace_name}
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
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
