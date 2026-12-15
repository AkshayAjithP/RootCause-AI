import { RefreshCw } from 'lucide-react'
import { useSystemHealth } from '../../hooks/useSystemHealth'
import { Badge, type BadgeProps } from '../ui/Badge'

const STATUS_BADGE_CONFIG: Record<
  'loading' | 'ready' | 'unavailable' | 'error',
  {
    variant: BadgeProps['variant']
    dotClass: string
    label: string
  }
> = {
  loading: {
    variant: 'neutral',
    dotClass: 'bg-ink-muted animate-pulse dark:bg-slate-400',
    label: 'API Checking',
  },
  ready: {
    variant: 'success',
    dotClass: 'bg-emerald-500',
    label: 'API Connected',
  },
  unavailable: {
    variant: 'warning',
    dotClass: 'bg-amber-500',
    label: 'API Unavailable',
  },
  error: {
    variant: 'danger',
    dotClass: 'bg-rose-500',
    label: 'API Error',
  },
}

export function BackendStatusBadge() {
  const { status, data, error, correlationId, refetch } = useSystemHealth()
  const config = STATUS_BADGE_CONFIG[status]

  const detailTitle =
    status === 'ready' && data
      ? `${data.name} v${data.version} (${data.environment})${correlationId ? ` · ID: ${correlationId}` : ''}`
      : error
        ? `${error.message}${correlationId ? ` · ID: ${correlationId}` : ''}`
        : 'Checking backend readiness'

  return (
    <div
      className="inline-flex items-center gap-1.5"
      title={detailTitle}
      aria-live="polite"
    >
      <Badge variant={config.variant} className="gap-1.5 py-1">
        <span
          className={`h-1.5 w-1.5 rounded-full ${config.dotClass}`}
          aria-hidden="true"
        />
        <span>{config.label}</span>
        {status === 'ready' && data && (
          <span className="hidden text-[11px] opacity-75 sm:inline">
            · v{data.version}
          </span>
        )}
      </Badge>

      {(status === 'unavailable' || status === 'error') && (
        <button
          type="button"
          onClick={refetch}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-sand bg-surface text-ink-secondary transition-colors hover:bg-surface-alt hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100 dark:focus-visible:ring-indigo-500"
          aria-label="Retry backend health check"
          title="Retry backend health check"
        >
          <RefreshCw className="h-3 w-3" aria-hidden="true" />
        </button>
      )}
    </div>
  )
}
