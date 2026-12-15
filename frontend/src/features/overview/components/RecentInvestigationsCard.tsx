import { ArrowUpRight, Clock, UserCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge, type BadgeProps } from '../../../components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../../../components/ui/Card'
import type { InvestigationStatus, RecentInvestigationItem } from '../types'

interface RecentInvestigationsCardProps {
  items: readonly RecentInvestigationItem[]
}

const STATUS_BADGE: Record<InvestigationStatus, BadgeProps['variant']> = {
  'In Progress': 'info',
  'Root Cause Identified': 'success',
  'Awaiting Sign-off': 'warning',
}

export function RecentInvestigationsCard({
  items,
}: RecentInvestigationsCardProps) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-4">
        <div>
          <CardTitle>Recent Investigations</CardTitle>
          <CardDescription>
            Active root-cause reviews and analyst assignments
          </CardDescription>
        </div>
        <Link
          to="/investigations"
          className="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-accent hover:text-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent dark:text-indigo-400 dark:hover:text-indigo-300 dark:focus-visible:ring-indigo-500"
        >
          View all
          <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </CardHeader>

      <CardContent className="divide-y divide-sand/70 p-0 dark:divide-slate-800/80">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex flex-col gap-2.5 px-5 py-4 transition-colors hover:bg-surface-alt/50 sm:flex-row sm:items-center sm:justify-between dark:hover:bg-slate-800/30"
          >
            <div className="min-w-0 space-y-1">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-medium text-ink-muted dark:text-slate-500">
                  {item.id}
                </span>
                <p className="truncate text-sm font-medium text-ink dark:text-slate-100">
                  {item.title}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-secondary dark:text-slate-400">
                <span className="inline-flex items-center gap-1.5">
                  <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  {item.assignedAnalyst}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  {item.lastUpdated}
                </span>
                <span>{item.linkedExceptions} linked exceptions</span>
              </div>
            </div>

            <div className="shrink-0">
              <Badge variant={STATUS_BADGE[item.status]}>{item.status}</Badge>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
