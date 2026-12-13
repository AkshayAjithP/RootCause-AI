import { Menu, Moon, PanelLeft, Sun, User } from 'lucide-react'
import { useTheme } from '../../hooks/useTheme'

interface HeaderProps {
  pageTitle: string
  sidebarCollapsed: boolean
  mobileOpen: boolean
  onOpenMobileMenu: () => void
  onToggleSidebar: () => void
}

export function Header({
  pageTitle,
  sidebarCollapsed,
  mobileOpen,
  onOpenMobileMenu,
  onToggleSidebar,
}: HeaderProps) {
  const { theme, toggleTheme } = useTheme()

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-sm sm:px-6 dark:border-slate-800 dark:bg-slate-900/90">
      <div className="flex min-w-0 items-center gap-3">
        {/* Mobile drawer trigger */}
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 lg:hidden dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
          aria-label="Open navigation menu"
          aria-expanded={mobileOpen}
          aria-controls="mobile-navigation-drawer"
        >
          <Menu className="h-4.5 w-4.5" />
        </button>

        {/* Desktop sidebar toggle */}
        <button
          type="button"
          onClick={onToggleSidebar}
          className="hidden h-8 w-8 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 lg:inline-flex dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!sidebarCollapsed}
          title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          <PanelLeft className="h-4.5 w-4.5" />
        </button>

        <div className="h-4 w-px bg-slate-200 hidden lg:block dark:bg-slate-800" />

        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100">
            {pageTitle}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3">
        {/* Theme toggle */}
        <button
          type="button"
          onClick={toggleTheme}
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          aria-label={
            theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'
          }
          title={
            theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'
          }
        >
          {theme === 'dark' ? (
            <Sun className="h-4 w-4" />
          ) : (
            <Moon className="h-4 w-4" />
          )}
        </button>

        {/* User profile area (static placeholder, no auth yet) */}
        <div className="flex items-center gap-2.5 rounded-lg border border-slate-200/80 bg-slate-50/70 py-1.5 pr-3 pl-1.5 dark:border-slate-800 dark:bg-slate-800/50">
          <div
            className="flex h-7 w-7 items-center justify-center rounded-md bg-indigo-600/10 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300"
            aria-hidden="true"
          >
            <User className="h-4 w-4" />
          </div>
          <div className="hidden text-left leading-tight sm:block">
            <p className="text-xs font-medium text-slate-900 dark:text-slate-100">
              Alex Morgan
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Controls Lead
            </p>
          </div>
        </div>
      </div>
    </header>
  )
}
