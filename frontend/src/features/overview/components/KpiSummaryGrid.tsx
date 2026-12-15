import { Badge } from '../../../components/ui/Badge'
import { Card, CardContent } from '../../../components/ui/Card'
import type { KpiSummaryItem } from '../types'

interface KpiSummaryGridProps {
  items: readonly KpiSummaryItem[]
}

const DELTA_BADGE_VARIANT: Record<
  KpiSummaryItem['deltaTone'],
  'success' | 'danger' | 'neutral'
> = {
  positive: 'success',
  negative: 'danger',
  neutral: 'neutral',
}

export function KpiSummaryGrid({ items }: KpiSummaryGridProps) {
  return (
    <section aria-label="Key metrics">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {items.map((item) => {
          const Icon = item.icon
          return (
            <Card
              key={item.id}
              className="transition-colors hover:border-ink-muted/60 dark:hover:border-slate-700"
            >
              <CardContent className="p-5">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-xs font-medium text-ink-secondary dark:text-slate-400">
                    {item.label}
                  </p>
                  <div
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-surface-alt text-ink-secondary dark:bg-slate-800 dark:text-slate-300"
                    aria-hidden="true"
                  >
                    <Icon className="h-4 w-4" />
                  </div>
                </div>

                <div className="mt-3 flex items-baseline justify-between gap-2">
                  <p className="text-2xl font-semibold tracking-tight text-ink tabular-nums sm:text-[26px] dark:text-slate-50">
                    {item.value}
                  </p>
                  <Badge variant={DELTA_BADGE_VARIANT[item.deltaTone]}>
                    {item.delta}
                  </Badge>
                </div>

                <p className="mt-2 text-xs text-ink-secondary dark:text-slate-400">
                  {item.subtitle}
                </p>
              </CardContent>
            </Card>
          )
        })}
      </div>
    </section>
  )
}
