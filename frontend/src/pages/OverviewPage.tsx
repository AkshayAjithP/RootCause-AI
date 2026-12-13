import { useContext } from 'react'
import { Calendar } from 'lucide-react'
import { AuthContext } from '../app/AuthContext'
import { PageShell } from '../components/layout/PageShell'
import { BackendStatusBadge } from '../components/system/BackendStatusBadge'
import { Badge } from '../components/ui/Badge'
import { ExceptionDistributionCard } from '../features/overview/components/ExceptionDistributionCard'
import { KpiSummaryGrid } from '../features/overview/components/KpiSummaryGrid'
import { RecentActivityCard } from '../features/overview/components/RecentActivityCard'
import { RecentExceptionsTable } from '../features/overview/components/RecentExceptionsTable'
import { RecentInvestigationsCard } from '../features/overview/components/RecentInvestigationsCard'
import {
  EXCEPTION_DISTRIBUTION,
  OVERVIEW_KPI_CARDS,
  RECENT_ACTIVITY,
  RECENT_EXCEPTIONS,
  RECENT_INVESTIGATIONS,
} from '../features/overview/mockData'

export function OverviewPage() {
  const auth = useContext(AuthContext)
  const firstName = auth?.user?.full_name.trim().split(/\s+/)[0]
  const greeting = firstName ? `Welcome back, ${firstName}` : 'Welcome back'

  return (
    <PageShell
      title={greeting}
      description="Monitor financial control health, triage open invoice exceptions, and track active root-cause investigations across your connected ledgers."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <BackendStatusBadge />
          <Badge variant="neutral" className="gap-1.5 py-1">
            <Calendar className="h-3 w-3" aria-hidden="true" />
            Q4 FY26 · Last 30 days
          </Badge>
          <Badge variant="info" className="py-1">
            Sample Data
          </Badge>
        </div>
      }
    >
      <div className="space-y-6">
        <KpiSummaryGrid items={OVERVIEW_KPI_CARDS} />

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          <div className="xl:col-span-2">
            <RecentExceptionsTable rows={RECENT_EXCEPTIONS} />
          </div>
          <ExceptionDistributionCard items={EXCEPTION_DISTRIBUTION} />
        </div>

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          <div className="xl:col-span-2">
            <RecentInvestigationsCard items={RECENT_INVESTIGATIONS} />
          </div>
          <RecentActivityCard items={RECENT_ACTIVITY} />
        </div>
      </div>
    </PageShell>
  )
}
