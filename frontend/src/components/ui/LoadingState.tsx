import { Loader2 } from 'lucide-react'
import { Card, CardContent } from './Card'

interface LoadingStateProps {
  title?: string
  description?: string
  contained?: boolean
  className?: string
}

export function LoadingState({
  title = 'Loading workspace',
  description = 'Preparing records and interface controls...',
  contained = true,
  className = '',
}: LoadingStateProps) {
  const content = (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-col items-center justify-center px-6 py-12 text-center ${className}`.trim()}
    >
      <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400">
        <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
      </div>
      <p className="mt-3 text-sm font-medium text-slate-900 dark:text-slate-100">
        {title}
      </p>
      {description && (
        <p className="mt-1 max-w-sm text-xs leading-relaxed text-slate-500 dark:text-slate-400">
          {description}
        </p>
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
