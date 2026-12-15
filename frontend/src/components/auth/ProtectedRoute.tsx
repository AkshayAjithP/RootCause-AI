import type { ReactNode } from 'react'
import { AlertTriangle, RefreshCw, ShieldAlert } from 'lucide-react'
import { Link, Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import type { WorkspaceRole } from '../../types/auth'
import { AuthLayout } from './AuthLayout'
import { LoadingState } from '../ui/LoadingState'

const AUTH_ONLY_PATHS = new Set([
  '/login',
  '/forgot-password',
  '/reset-password',
  '/change-password',
])

export function getSafeRedirectPath(rawPath: unknown): string {
  if (typeof rawPath !== 'string') {
    return '/overview'
  }
  const trimmed = rawPath.trim()
  if (
    !trimmed.startsWith('/') ||
    trimmed.startsWith('//') ||
    trimmed.includes('\\') ||
    trimmed.includes('://')
  ) {
    return '/overview'
  }
  const pathname = trimmed.split('?')[0].split('#')[0]
  if (AUTH_ONLY_PATHS.has(pathname)) {
    return '/overview'
  }
  return trimmed
}

interface ProtectedRouteProps {
  children?: ReactNode
  allowPasswordChangePending?: boolean
  requireSuperAdmin?: boolean
  requireWorkspaceMembership?: boolean
  allowAdministrationAccess?: boolean
  allowedWorkspaceRoles?: WorkspaceRole[]
}

export function ProtectedRoute({
  children,
  allowPasswordChangePending = false,
  requireSuperAdmin = false,
  requireWorkspaceMembership = false,
  allowAdministrationAccess = false,
  allowedWorkspaceRoles,
}: ProtectedRouteProps) {
  const location = useLocation()
  const {
    status,
    user,
    mustChangePassword,
    activeMembership,
    unavailableMessage,
    retryInitialization,
  } = useAuth()

  if (status === 'initializing') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-cream px-4 dark:bg-slate-950">
        <div className="w-full max-w-md">
          <LoadingState
            title="Verifying session"
            description="Checking your authentication status with RootCause AI..."
          />
        </div>
      </div>
    )
  }

  if (status === 'unavailable') {
    return (
      <AuthLayout
        title="Service temporarily unavailable"
        subtitle="We could not reach the authentication service to verify your session."
      >
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle
              className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400"
              aria-hidden="true"
            />
            <p className="leading-relaxed">
              {unavailableMessage ??
                'Unable to reach the backend service. Please try again.'}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void retryInitialization()}
          className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none dark:bg-indigo-600 dark:hover:bg-indigo-700 dark:focus-visible:ring-indigo-500"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry session check
        </button>
      </AuthLayout>
    )
  }

  if (status === 'unauthenticated' || !user) {
    const requestedPath = `${location.pathname}${location.search}`
    const safeTarget = getSafeRedirectPath(requestedPath)
    return <Navigate to="/login" state={{ from: safeTarget }} replace />
  }

  if (mustChangePassword && !allowPasswordChangePending) {
    return <Navigate to="/change-password" replace />
  }

  if (requireSuperAdmin && !user.is_super_admin) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <div className="rounded-xl border border-sand bg-surface p-6 text-center dark:border-slate-800 dark:bg-slate-900">
          <ShieldAlert
            className="mx-auto h-8 w-8 text-rose-500"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold text-ink dark:text-slate-100">
            Platform administration access required
          </h2>
          <p className="mt-1.5 text-sm text-ink-secondary dark:text-slate-400">
            This section is restricted to platform Super Administrators.
          </p>
          <Link
            to="/overview"
            className="mt-4 inline-flex items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover dark:bg-indigo-600 dark:hover:bg-indigo-700"
          >
            Return to Overview
          </Link>
        </div>
      </div>
    )
  }

  if (
    allowAdministrationAccess &&
    !user.is_super_admin &&
    activeMembership?.role !== 'workspace_admin'
  ) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <div className="rounded-xl border border-sand bg-surface p-6 text-center dark:border-slate-800 dark:bg-slate-900">
          <ShieldAlert
            className="mx-auto h-8 w-8 text-rose-500"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold text-ink dark:text-slate-100">
            Administration access required
          </h2>
          <p className="mt-1.5 text-sm text-ink-secondary dark:text-slate-400">
            Only Super Administrators or Workspace Admins can access this
            section.
          </p>
          <Link
            to="/overview"
            className="mt-4 inline-flex items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover dark:bg-indigo-600 dark:hover:bg-indigo-700"
          >
            Return to Overview
          </Link>
        </div>
      </div>
    )
  }

  if (requireWorkspaceMembership && !activeMembership) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <div className="rounded-xl border border-sand bg-surface p-6 text-center dark:border-slate-800 dark:bg-slate-900">
          <ShieldAlert
            className="mx-auto h-8 w-8 text-amber-500"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold text-ink dark:text-slate-100">
            Workspace membership required
          </h2>
          <p className="mt-1.5 text-sm text-ink-secondary dark:text-slate-400">
            You do not have an active workspace membership. Contact an
            administrator to be invited to a workspace.
          </p>
          {user.is_super_admin && (
            <Link
              to="/administration"
              className="mt-4 inline-flex items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover dark:bg-indigo-600 dark:hover:bg-indigo-700"
            >
              Go to Administration
            </Link>
          )}
        </div>
      </div>
    )
  }

  if (
    allowedWorkspaceRoles &&
    allowedWorkspaceRoles.length > 0 &&
    (!activeMembership || !allowedWorkspaceRoles.includes(activeMembership.role))
  ) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <div className="rounded-xl border border-sand bg-surface p-6 text-center dark:border-slate-800 dark:bg-slate-900">
          <ShieldAlert
            className="mx-auto h-8 w-8 text-amber-500"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold text-ink dark:text-slate-100">
            Workspace permission required
          </h2>
          <p className="mt-1.5 text-sm text-ink-secondary dark:text-slate-400">
            Your active workspace role does not include access to this section.
          </p>
          <Link
            to="/overview"
            className="mt-4 inline-flex items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover dark:bg-indigo-600 dark:hover:bg-indigo-700"
          >
            Return to Overview
          </Link>
        </div>
      </div>
    )
  }

  return children ? <>{children}</> : <Outlet />
}
