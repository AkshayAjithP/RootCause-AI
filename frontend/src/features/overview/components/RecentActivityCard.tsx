import {
  AlertTriangle,
  FileUp,
  SearchCheck,
  ShieldCheck,
  type LucideIcon,
} from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../../../components/ui/Card'
import type { ActivityItem } from '../types'

interface RecentActivityCardProps {
  items: readonly ActivityItem[]
}

const CATEGORY_ICON: Record<ActivityItem['category'], LucideIcon> = {
  exception: AlertTriangle,
  investigation: SearchCheck,
  import: FileUp,
  policy: ShieldCheck,
}

const CATEGORY_STYLE: Record<ActivityItem['category'], string> = {
  exception:
    'bg-amber-50 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400',
  investigation:
    'bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400',
  import: 'bg-sky-50 text-sky-600 dark:bg-sky-950/60 dark:text-sky-400',
  policy:
    'bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400',
}

export function RecentActivityCard({ items }: RecentActivityCardProps) {
  return (
    <Card className="flex flex-col">
      <CardHeader>
        <CardTitle>Recent Activity</CardTitle>
        <CardDescription>
          Audit log of recent control, import, and investigation events
        </CardDescription>
      </CardHeader>

      <CardContent className="flex-1">
        <ol className="space-y-4">
          {items.map((item) => {
            const Icon = CATEGORY_ICON[item.category]
            return (
              <li key={item.id} className="flex items-start gap-3">
                <div
                  className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${CATEGORY_STYLE[item.category]}`}
                  aria-hidden="true"
                >
                  <Icon className="h-3.5 w-3.5" />
                </div>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                    <span className="font-medium text-slate-900 dark:text-slate-100">
                      {item.actor}
                    </span>{' '}
                    {item.action}{' '}
                    <span className="font-medium text-slate-900 dark:text-slate-100">
                      {item.target}
                    </span>
                  </p>
                  <p className="text-[11px] text-slate-400 dark:text-slate-500">
                    {item.timestamp}
                  </p>
                </div>
              </li>
            )
          })}
        </ol>
      </CardContent>
    </Card>
  )
}
