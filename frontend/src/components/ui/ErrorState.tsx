import { AlertTriangle, RotateCcw } from 'lucide-react'
import { Button } from './Button'
import { Card, CardContent } from './Card'

interface ErrorStateProps {
  title?: string
  description?: string
  detail?: string
  onRetry?: () => void
  retryLabel?: string
  contained?: boolean
  className?: string
}

export function ErrorState({
  title = 'Unable to load this section',
  description = 'An unexpected issue prevented this view from displaying. Please try again.',
  detail,
  onRetry,
  retryLabel = 'Retry',
  contained = true,
  className = '',
}: ErrorStateProps) {
  const content = (
    <div
      role="alert"
      className={`flex flex-col items-center justify-center px-6 py-10 text-center ${className}`.trim()}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-rose-50 text-rose-600 dark:bg-rose-950/60 dark:text-rose-400">
        <AlertTriangle className="h-5 w-5" aria-hidden="true" />
      </div>
      <h2 className="mt-3 text-sm font-semibold text-ink dark:text-slate-100">
        {title}
      </h2>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-ink-secondary dark:text-slate-400">
        {description}
      </p>
      {detail && (
        <p className="mt-3 max-w-md rounded-lg border border-sand bg-surface-alt px-3 py-1.5 font-mono text-[11px] text-ink-secondary dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          {detail}
        </p>
      )}
      {onRetry && (
        <div className="mt-4">
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            {retryLabel}
          </Button>
        </div>
      )}
    </div>
  )

  if (!contained) {
    return content
  }

  return (
    <Card>
      <CardContent className="p-0">{content}</CardContent>
    </Card>
  )
}
