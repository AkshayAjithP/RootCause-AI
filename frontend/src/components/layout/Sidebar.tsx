import { ChevronLeft, ChevronRight, X } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import {
  NAV_SECTIONS,
  NAVIGATION_ITEMS,
  isNavItemVisible,
} from '../../config/navigation'
import { useAuth } from '../../hooks/useAuth'
import { BrandLogo } from './BrandLogo'

interface SidebarProps {
  collapsed: boolean
  mobileOpen: boolean
  onToggleCollapse: () => void
  onCloseMobile: () => void
}

export function Sidebar({
  collapsed,
  mobileOpen,
  onToggleCollapse,
  onCloseMobile,
}: SidebarProps) {
  const { user, activeMembership } = useAuth()

  const renderNavContent = (isCompact: boolean) => (
    <div className="flex h-full flex-col">
      {/* Brand header */}
      <div
        className={`flex h-16 shrink-0 items-center border-b border-sand px-4 dark:border-slate-800 ${
          isCompact ? 'justify-center px-2' : 'justify-between'
        }`}
      >
        <NavLink
          to="/overview"
          onClick={onCloseMobile}
          className="rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:focus-visible:ring-indigo-500"
          aria-label="RootCause AI Overview"
        >
          <BrandLogo collapsed={isCompact} />
        </NavLink>

        {/* Close button on mobile drawer */}
        <button
          type="button"
          onClick={onCloseMobile}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-secondary hover:bg-surface-alt hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent lg:hidden dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100 dark:focus-visible:ring-indigo-500"
          aria-label="Close navigation menu"
        >
          <X className="h-4.5 w-4.5" />
        </button>
      </div>

      {/* Navigation links */}
      <nav
        aria-label="Primary navigation"
        className="flex-1 space-y-6 overflow-y-auto px-3 py-4"
      >
        {NAV_SECTIONS.map((section) => {
          const items = NAVIGATION_ITEMS.filter(
            (item) =>
              item.section === section.key &&
              isNavItemVisible(item, user, activeMembership),
          )
          if (items.length === 0) {
            return null
          }
          return (
            <div key={section.key}>
              {!isCompact && (
                <p className="mb-2 px-2.5 text-[11px] font-semibold tracking-wider text-ink-muted uppercase dark:text-slate-500">
                  {section.label}
                </p>
              )}
              <ul className="space-y-1">
                {items.map((item) => {
                  const Icon = item.icon
                  return (
                    <li key={item.id}>
                      <NavLink
                        to={item.path}
                        onClick={onCloseMobile}
                        title={isCompact ? item.label : undefined}
                        aria-label={isCompact ? item.label : undefined}
                        className={({ isActive }) =>
                          `group flex items-center rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:focus-visible:ring-indigo-500 ${
                            isCompact
                              ? 'justify-center px-2 py-2.5'
                              : 'gap-3 px-2.5 py-2'
                          } ${
                            isActive
                              ? 'bg-accent/10 text-accent shadow-[inset_3px_0_0_var(--color-accent)] dark:bg-indigo-950/60 dark:text-indigo-300 dark:shadow-none'
                              : 'text-ink-secondary hover:bg-surface-alt hover:text-ink dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100'
                          }`
                        }
                      >
                        {({ isActive }) => (
                          <>
                            <Icon
                              className={`h-4.5 w-4.5 shrink-0 transition-colors ${
                                isActive
                                  ? 'text-accent dark:text-indigo-400'
                                  : 'text-ink-muted group-hover:text-ink dark:text-slate-500 dark:group-hover:text-slate-200'
                              }`}
                              aria-hidden="true"
                            />
                            {!isCompact && (
                              <span className="truncate">{item.label}</span>
                            )}
                          </>
                        )}
                      </NavLink>
                    </li>
                  )
                })}
              </ul>
            </div>
          )
        })}
      </nav>

      {/* Desktop collapse toggle footer */}
      <div className="hidden border-t border-sand p-3 lg:block dark:border-slate-800">
        <button
          type="button"
          onClick={onToggleCollapse}
          className={`flex w-full items-center rounded-lg py-2 text-xs font-medium text-ink-secondary transition-colors hover:bg-surface-alt hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100 dark:focus-visible:ring-indigo-500 ${
            isCompact ? 'justify-center px-2' : 'justify-between px-2.5'
          }`}
          aria-label={isCompact ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!isCompact}
        >
          {!isCompact && <span>Collapse sidebar</span>}
          {isCompact ? (
            <ChevronRight className="h-4 w-4" />
          ) : (
            <ChevronLeft className="h-4 w-4" />
          )}
        </button>
      </div>
    </div>
  )

  return (
    <>
      {/* Desktop / large tablet persistent sidebar */}
      <aside
        className={`hidden shrink-0 border-r border-sand bg-surface transition-[width] duration-200 lg:block dark:border-slate-800 dark:bg-slate-900 ${
          collapsed ? 'w-[72px]' : 'w-64'
        }`}
      >
        <div className="sticky top-0 h-screen">{renderNavContent(collapsed)}</div>
      </aside>

      {/* Mobile / tablet slide-over drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-ink/35 backdrop-blur-[1px] dark:bg-slate-950/40"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside
            id="mobile-navigation-drawer"
            className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r border-sand bg-surface shadow-xl dark:border-slate-800 dark:bg-slate-900"
          >
            {renderNavContent(false)}
          </aside>
        </div>
      )}
    </>
  )
}
