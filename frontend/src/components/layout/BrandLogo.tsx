interface BrandLogoProps {
  collapsed?: boolean
}

export function BrandLogo({ collapsed = false }: BrandLogoProps) {
  return (
    <div className="flex items-center gap-2.5 overflow-hidden">
      <div
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-xs dark:bg-indigo-500"
        aria-hidden="true"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          className="h-4.5 w-4.5"
          stroke="currentColor"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 17L10 12L13 15L19 7" />
          <path d="M15 7H19V11" />
          <circle cx="5" cy="17" r="1.5" fill="currentColor" stroke="none" />
        </svg>
      </div>

      {!collapsed && (
        <div className="flex min-w-0 flex-col leading-none">
          <span className="truncate text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            RootCause AI
          </span>
          <span className="mt-0.5 truncate text-[11px] font-medium text-slate-500 dark:text-slate-400">
            Financial Controls
          </span>
        </div>
      )}
    </div>
  )
}
