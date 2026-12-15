import { ArrowLeft, Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageShell } from '../components/layout/PageShell'
import { Badge } from '../components/ui/Badge'
import { Card, CardContent } from '../components/ui/Card'

export function NotFoundPage() {
  return (
    <PageShell
      title="Page Not Found"
      description="The requested route does not exist or may have been moved."
      actions={<Badge variant="warning">404</Badge>}
    >
      <Card>
        <CardContent className="flex flex-col items-center justify-center px-6 py-14 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-surface-alt text-ink-secondary dark:bg-slate-800 dark:text-slate-300">
            <Compass className="h-6 w-6" aria-hidden="true" />
          </div>

          <p className="mt-4 text-xs font-semibold tracking-wider text-accent uppercase dark:text-indigo-400">
            Error 404
          </p>
          <h2 className="mt-1 text-lg font-semibold tracking-tight text-ink dark:text-slate-50">
            We could not find that page
          </h2>
          <p className="mt-2 max-w-md text-sm leading-relaxed text-ink-secondary dark:text-slate-400">
            Verify the URL or return to the Overview dashboard to continue
            navigating RootCause AI.
          </p>

          <Link
            to="/overview"
            className="mt-6 inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-white transition-colors hover:bg-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-surface dark:bg-indigo-500 dark:hover:bg-indigo-400 dark:focus-visible:ring-indigo-500 dark:focus-visible:ring-offset-slate-950"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to Overview
          </Link>
        </CardContent>
      </Card>
    </PageShell>
  )
}
