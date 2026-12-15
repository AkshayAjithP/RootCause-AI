import { useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, ArrowLeft, KeyRound, Loader2, LogOut } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { AuthLayout } from '../../components/auth/AuthLayout'
import { PasswordInput } from '../../components/auth/PasswordInput'
import { useAuth } from '../../hooks/useAuth'
import { ApiClientError } from '../../lib/apiClient'

export function ChangePasswordPage() {
  const navigate = useNavigate()
  const { user, mustChangePassword, completePasswordChange, logout } =
    useAuth()

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  useEffect(() => {
    document.title = 'Change password | RootCause AI'
  }, [])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!currentPassword) {
      setErrorMessage('Enter your current password.')
      return
    }
    if (newPassword.length < 10) {
      setErrorMessage('New password must be at least 10 characters.')
      return
    }
    if (newPassword !== confirmPassword) {
      setErrorMessage('New password and confirmation do not match.')
      return
    }

    setSubmitting(true)
    setErrorMessage(null)

    try {
      await completePasswordChange(currentPassword, newPassword)
      navigate('/login', { replace: true })
    } catch (error) {
      if (error instanceof ApiClientError) {
        setErrorMessage(error.message)
      } else {
        setErrorMessage('Unable to update password. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title={
        mustChangePassword
          ? 'Password update required'
          : 'Change your password'
      }
      subtitle={
        mustChangePassword
          ? `Welcome${user ? `, ${user.full_name}` : ''}. You must replace your initial password before accessing workspaces.`
          : 'Updating your password revokes all active sessions across devices.'
      }
    >
      {errorMessage && (
        <div
          role="alert"
          className="mb-4 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{errorMessage}</span>
        </div>
      )}

      <form onSubmit={(event) => void handleSubmit(event)} className="space-y-4">
        <div>
          <label
            htmlFor="current-password"
            className="block text-sm font-medium text-ink dark:text-slate-300"
          >
            Current password
          </label>
          <PasswordInput
            id="current-password"
            name="current_password"
            autoComplete="current-password"
            required
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            placeholder="Enter current password"
            toggleLabel="current password"
          />
        </div>

        <div>
          <label
            htmlFor="change-new-password"
            className="block text-sm font-medium text-ink dark:text-slate-300"
          >
            New password
          </label>
          <PasswordInput
            id="change-new-password"
            name="new_password"
            autoComplete="new-password"
            required
            minLength={10}
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            placeholder="Minimum 10 characters"
            toggleLabel="new password"
          />
        </div>

        <div>
          <label
            htmlFor="change-confirm-password"
            className="block text-sm font-medium text-ink dark:text-slate-300"
          >
            Confirm new password
          </label>
          <PasswordInput
            id="change-confirm-password"
            name="confirm_password"
            autoComplete="new-password"
            required
            minLength={10}
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            placeholder="Re-enter new password"
            toggleLabel="confirm new password"
          />
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60 dark:bg-indigo-600 dark:hover:bg-indigo-700 dark:focus-visible:ring-indigo-500"
        >
          {submitting ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <KeyRound className="h-4 w-4" aria-hidden="true" />
          )}
          <span>{submitting ? 'Updating...' : 'Update password'}</span>
        </button>
      </form>

      <div className="mt-5 flex items-center justify-between text-xs">
        {!mustChangePassword ? (
          <Link
            to="/overview"
            className="inline-flex items-center gap-1.5 font-medium text-ink-secondary hover:text-ink dark:text-slate-400 dark:hover:text-slate-200"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to dashboard
          </Link>
        ) : (
          <span className="text-ink-secondary dark:text-slate-400">
            Session will refresh after update
          </span>
        )}
        <button
          type="button"
          onClick={() => void logout()}
          className="inline-flex items-center gap-1.5 font-medium text-ink-secondary hover:text-ink dark:text-slate-400 dark:hover:text-slate-200"
        >
          <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
          Sign out
        </button>
      </div>
    </AuthLayout>
  )
}
