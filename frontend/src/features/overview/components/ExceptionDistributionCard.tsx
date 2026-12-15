import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../../../components/ui/Card'
import type { DiscrepancyDistributionItem } from '../types'

interface ExceptionDistributionCardProps {
  items: readonly DiscrepancyDistributionItem[]
}

const RADIUS = 52
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

export function ExceptionDistributionCard({
  items,
}: ExceptionDistributionCardProps) {
  const totalCount = items.reduce((sum, item) => sum + item.count, 0)

  const { segments } = items.reduce<{
    segments: Array<
      (typeof items)[number] & { dashLength: number; dashOffset: number }
    >
    cumulativePercent: number
  }>(
    (acc, item) => {
      const fraction = totalCount > 0 ? item.count / totalCount : 0
      const dashLength = fraction * CIRCUMFERENCE
      const dashOffset = -acc.cumulativePercent * CIRCUMFERENCE
      return {
        segments: [
          ...acc.segments,
          {
            ...item,
            dashLength,
            dashOffset,
          },
        ],
        cumulativePercent: acc.cumulativePercent + fraction,
      }
    },
    { segments: [], cumulativePercent: 0 },
  )

  return (
    <Card className="flex flex-col">
      <CardHeader>
        <CardTitle>Exception Distribution</CardTitle>
        <CardDescription>
          Open exceptions grouped by discrepancy type
        </CardDescription>
      </CardHeader>

      <CardContent className="flex flex-1 flex-col justify-between gap-6">
        <div className="flex flex-col items-center gap-6 sm:flex-row lg:flex-col xl:flex-row">
          {/* Responsive SVG Donut */}
          <div className="relative flex h-36 w-36 shrink-0 items-center justify-center">
            <svg
              viewBox="0 0 140 140"
              className="h-full w-full -rotate-90"
              role="img"
              aria-label={`Exception distribution chart totaling ${totalCount} open exceptions`}
            >
              <circle
                cx="70"
                cy="70"
                r={RADIUS}
                fill="transparent"
                strokeWidth="16"
                className="stroke-surface-alt dark:stroke-slate-800"
              />
              {segments.map((segment) => (
                <circle
                  key={segment.type}
                  cx="70"
                  cy="70"
                  r={RADIUS}
                  fill="transparent"
                  stroke={segment.strokeColor}
                  strokeWidth="16"
                  strokeDasharray={`${segment.dashLength} ${CIRCUMFERENCE}`}
                  strokeDashoffset={segment.dashOffset}
                  strokeLinecap="butt"
                />
              ))}
            </svg>

            <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
              <span className="text-2xl font-semibold tracking-tight text-ink tabular-nums dark:text-slate-50">
                {totalCount}
              </span>
              <span className="text-[11px] font-medium text-ink-secondary dark:text-slate-400">
                Open Total
              </span>
            </div>
          </div>

          {/* Breakdown list */}
          <div className="w-full flex-1 space-y-3">
            {items.map((item) => (
              <div key={item.type} className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2 w-2 rounded-full ${item.dotClass}`}
                      aria-hidden="true"
                    />
                    <span className="font-medium text-ink dark:text-slate-200">
                      {item.type}
                    </span>
                  </div>
                  <span className="text-ink-secondary tabular-nums dark:text-slate-400">
                    {item.count} ({item.percentage}%)
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-alt dark:bg-slate-800">
                  <div
                    className={`h-full rounded-full ${item.barClass}`}
                    style={{ width: `${item.percentage}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
