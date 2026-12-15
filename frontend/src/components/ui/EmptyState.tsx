import type { ReactNode } from 'react'
import { Inbox, type LucideIcon } from 'lucide-react'
import { Card, CardContent } from './Card'

interface EmptyStateProps {
  icon?: LucideIcon
  title: string
  description: string
  action?: ReactNode
  contained?: boolean
  className?: string
}

export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  action,
  contained = true,
  className = '',
}: EmptyStateProps) {
  const content = (
    <div
      className={`flex flex-col items-center justify-center px-6 py-12 text-center ${className}`.trim()}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-surface-alt text-ink-secondary dark:bg-slate-800 dark:text-slate-400">
        <Icon className="h-5 w-5" aria-hidden="true" />
      </div>
      <h2 className="mt-3 text-sm font-semibold text-ink dark:text-slate-100">
        {title}
      </h2>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-ink-secondary dark:text-slate-400">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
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
