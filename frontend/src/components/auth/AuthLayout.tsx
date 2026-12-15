import type { ReactNode } from 'react'
import { Moon, ShieldCheck, Sun } from 'lucide-react'
import { useTheme } from '../../hooks/useTheme'

interface AuthLayoutProps {
  title: string
  subtitle: string
  children: ReactNode
}

export function AuthLayout({ title, subtitle, children }: AuthLayoutProps) {
  const { theme, toggleTheme } = useTheme()

  return (
    <div className="min-h-screen bg-cream text-ink dark:bg-slate-950 dark:text-slate-100">
      <div className="mx-auto flex min-h-screen max-w-6xl flex-col px-4 py-6 sm:px-6 lg:px-8">
        <header className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent text-white shadow-xs dark:bg-indigo-600">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <span className="text-sm font-semibold tracking-tight text-ink dark:text-slate-100">
                RootCause AI
              </span>
              <p className="text-xs text-ink-secondary dark:text-slate-400">
                Financial Investigation & Controls
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={toggleTheme}
            aria-label={
              theme === 'dark'
                ? 'Switch to light theme'
                : 'Switch to dark theme'
            }
            className="inline-flex items-center gap-2 rounded-lg border border-sand bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-surface-alt focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800 dark:focus-visible:ring-indigo-500"
          >
            {theme === 'dark' ? (
              <>
                <Sun className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Light</span>
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dark</span>
              </>
            )}
          </button>
        </header>

        <main className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-md rounded-2xl border border-sand bg-surface p-6 shadow-sm sm:p-8 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-6">
              <h1 className="text-xl font-semibold tracking-tight text-ink dark:text-slate-100">
                {title}
              </h1>
              <p className="mt-1.5 text-sm text-ink-secondary dark:text-slate-400">
                {subtitle}
              </p>
            </div>
            {children}
          </div>
        </main>
      </div>
    </div>
  )
}
