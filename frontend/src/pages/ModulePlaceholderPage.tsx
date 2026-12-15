import { CheckCircle2 } from 'lucide-react'
import { PageShell } from '../components/layout/PageShell'
import { Badge } from '../components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '../components/ui/Card'
import type { NavItem } from '../config/navigation'

interface ModulePlaceholderPageProps {
  item: NavItem
}

export function ModulePlaceholderPage({ item }: ModulePlaceholderPageProps) {
  const Icon = item.icon

  return (
    <PageShell
      title={item.label}
      description={item.description}
      actions={<Badge variant="info">Module Scaffold</Badge>}
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 text-accent dark:bg-indigo-950/60 dark:text-indigo-400">
                <Icon className="h-4.5 w-4.5" aria-hidden="true" />
              </div>
              <div>
                <CardTitle>{item.label} Workspace</CardTitle>
                <CardDescription>
                  Reserved workspace for upcoming {item.label.toLowerCase()} workflows.
                </CardDescription>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <p className="text-sm leading-relaxed text-ink-secondary dark:text-slate-300">
              This view is part of the RootCause AI navigation shell. Domain
              workflows, live data tables, and backend integrations will be
              connected in subsequent milestones.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Planned Scope</CardTitle>
            <CardDescription>
              Capabilities designated for this module
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {item.plannedCapabilities.map((capability) => (
                <li
                  key={capability}
                  className="flex items-start gap-2.5 text-sm text-ink-secondary dark:text-slate-300"
                >
                  <CheckCircle2
                    className="mt-0.5 h-4 w-4 shrink-0 text-ink-muted dark:text-slate-500"
                    aria-hidden="true"
                  />
                  <span>{capability}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </PageShell>
  )
}
