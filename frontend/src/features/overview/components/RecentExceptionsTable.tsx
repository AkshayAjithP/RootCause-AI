import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge, type BadgeProps } from '../../../components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../../../components/ui/Card'
import type {
  ExceptionSeverity,
  ExceptionStatus,
  RecentExceptionRow,
} from '../types'

interface RecentExceptionsTableProps {
  rows: readonly RecentExceptionRow[]
}

const SEVERITY_VARIANT: Record<ExceptionSeverity, BadgeProps['variant']> = {
  Critical: 'danger',
  High: 'warning',
  Medium: 'info',
  Low: 'neutral',
}

const STATUS_VARIANT: Record<ExceptionStatus, BadgeProps['variant']> = {
  Escalated: 'danger',
  'Under Review': 'warning',
  Open: 'info',
  Resolved: 'success',
}

export function RecentExceptionsTable({ rows }: RecentExceptionsTableProps) {
  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex flex-row items-center justify-between gap-4">
        <div>
          <CardTitle>Recent Exceptions</CardTitle>
          <CardDescription>
            Latest flagged invoice anomalies and control breaches awaiting triage
          </CardDescription>
        </div>
        <Link
          to="/exceptions"
          className="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-indigo-600 hover:text-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-indigo-400 dark:hover:text-indigo-300"
        >
          View all
          <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </CardHeader>

      <CardContent className="p-0">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200/80 bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                <th className="px-5 py-3">Supplier</th>
                <th className="px-4 py-3">Invoice #</th>
                <th className="px-4 py-3">Discrepancy Type</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3">Severity</th>
                <th className="px-5 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {rows.map((row) => (
                <tr
                  key={row.id}
                  className="transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/40"
                >
                  <td className="px-5 py-3.5">
                    <div className="font-medium text-slate-900 dark:text-slate-100">
                      {row.supplier}
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      {row.id}
                    </div>
                  </td>
                  <td className="px-4 py-3.5 font-mono text-xs text-slate-700 dark:text-slate-300">
                    {row.invoiceNumber}
                  </td>
                  <td className="px-4 py-3.5 text-slate-700 dark:text-slate-300">
                    {row.discrepancyType}
                  </td>
                  <td className="px-4 py-3.5 text-right font-medium text-slate-900 tabular-nums dark:text-slate-100">
                    {row.amount}
                  </td>
                  <td className="px-4 py-3.5">
                    <Badge variant={SEVERITY_VARIANT[row.severity]}>
                      {row.severity}
                    </Badge>
                  </td>
                  <td className="px-5 py-3.5">
                    <Badge variant={STATUS_VARIANT[row.status]}>
                      {row.status}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  )
}
