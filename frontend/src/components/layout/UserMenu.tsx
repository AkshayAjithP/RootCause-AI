import { useEffect, useRef, useState } from 'react'
import { ChevronDown, KeyRound, LogOut, Shield, User } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { formatWorkspaceRole } from './WorkspaceSwitcher'

export function UserMenu() {
  const navigate = useNavigate()
  const { user, activeMembership, logout, logoutAll } = useAuth()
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

  if (!user) {
    return null
  }

  const roleLabel = activeMembership
    ? formatWorkspaceRole(activeMembership.role)
    : user.is_super_admin
      ? 'Super Admin'
      : 'No workspace'

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="User account menu"
        className="flex items-center gap-2.5 rounded-lg border border-sand bg-surface-alt/60 py-1.5 pr-2.5 pl-1.5 transition-colors hover:bg-surface-alt focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none dark:border-slate-800 dark:bg-slate-800/50 dark:hover:bg-slate-800 dark:focus-visible:ring-indigo-500"
      >
        <div
          className="flex h-7 w-7 items-center justify-center rounded-md bg-accent/10 text-accent dark:bg-indigo-500/20 dark:text-indigo-300"
          aria-hidden="true"
        >
          <User className="h-4 w-4" />
        </div>
        <div className="hidden text-left leading-tight sm:block">
          <p className="max-w-[130px] truncate text-xs font-medium text-ink dark:text-slate-100">
            {user.full_name}
          </p>
          <p className="text-[11px] text-ink-secondary dark:text-slate-400">
            {roleLabel}
          </p>
        </div>
        <ChevronDown
          className="hidden h-3.5 w-3.5 text-ink-muted sm:block dark:text-slate-400"
          aria-hidden="true"
        />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Account actions"
          className="absolute right-0 z-50 mt-2 w-60 rounded-xl border border-sand bg-surface p-1.5 shadow-lg dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="border-b border-sand px-2.5 py-2 dark:border-slate-800">
            <p className="truncate text-xs font-semibold text-ink dark:text-slate-100">
              {user.full_name}
            </p>
            <p className="truncate text-[11px] text-ink-secondary dark:text-slate-400">
              {user.email}
            </p>
            {user.is_super_admin && (
              <span className="mt-1.5 inline-flex items-center gap-1 rounded bg-accent/10 px-1.5 py-0.5 text-[10px] font-medium text-accent dark:bg-indigo-950/60 dark:text-indigo-300">
                <Shield className="h-3 w-3" aria-hidden="true" />
                Platform Super Admin
              </span>
            )}
          </div>

          <div className="py-1">
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false)
                navigate('/change-password')
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-ink transition-colors hover:bg-surface-alt dark:text-slate-200 dark:hover:bg-slate-800"
            >
              <KeyRound className="h-3.5 w-3.5 text-ink-muted dark:text-slate-400" aria-hidden="true" />
              Change Password
            </button>

            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false)
                void logout()
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-ink transition-colors hover:bg-surface-alt dark:text-slate-200 dark:hover:bg-slate-800"
            >
              <LogOut className="h-3.5 w-3.5 text-ink-muted dark:text-slate-400" aria-hidden="true" />
              Sign Out
            </button>

            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false)
                void logoutAll()
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-rose-600 transition-colors hover:bg-rose-50 dark:text-rose-400 dark:hover:bg-rose-950/40"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Sign Out All Devices
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
