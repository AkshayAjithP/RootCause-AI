import {
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  FileUp,
  LayoutDashboard,
  SearchCheck,
  Settings,
  ShieldCheck,
  type LucideIcon,
} from 'lucide-react'

import type {
  AuthenticatedUserSummary,
  MembershipSummary,
} from '../types/auth'

export type NavSection = 'operations' | 'governance'

export interface NavItem {
  id: string
  label: string
  path: string
  icon: LucideIcon
  section: NavSection
  description: string
  plannedCapabilities: readonly string[]
}

export function isNavItemVisible(
  item: NavItem,
  user: AuthenticatedUserSummary | null,
  activeMembership: MembershipSummary | null,
): boolean {
  if (item.id === 'administration') {
    return Boolean(
      user?.is_super_admin || activeMembership?.role === 'workspace_admin',
    )
  }
  return Boolean(activeMembership)
}

export const NAV_SECTIONS: ReadonlyArray<{
  key: NavSection
  label: string
}> = [
  { key: 'operations', label: 'Operations' },
  { key: 'governance', label: 'Governance & System' },
]

export const NAVIGATION_ITEMS: readonly NavItem[] = [
  {
    id: 'overview',
    label: 'Overview',
    path: '/overview',
    icon: LayoutDashboard,
    section: 'operations',
    description:
      'Executive summary of financial controls, exception trends, and active root-cause investigations.',
    plannedCapabilities: [
      'Control health and exception volume indicators',
      'Recent investigation activity and resolution velocity',
      'Data import readiness and policy coverage overview',
    ],
  },
  {
    id: 'data-imports',
    label: 'Data Imports',
    path: '/data-imports',
    icon: FileUp,
    section: 'operations',
    description:
      'Ingest, validate, and monitor ledger, ERP, and payment source feeds.',
    plannedCapabilities: [
      'Structured file and connector ingestion workflows',
      'Schema validation and batch reconciliation checks',
      'Import history and ingestion audit logs',
    ],
  },
  {
    id: 'transactions',
    label: 'Transactions',
    path: '/transactions',
    icon: ArrowLeftRight,
    section: 'operations',
    description:
      'Browse, filter, and inspect normalized financial transactions across connected sources.',
    plannedCapabilities: [
      'High-volume transaction ledger with multi-field filtering',
      'Lineage inspection across source systems and batches',
      'Cross-reference to flagged exceptions and policies',
    ],
  },
  {
    id: 'exceptions',
    label: 'Exceptions',
    path: '/exceptions',
    icon: AlertTriangle,
    section: 'operations',
    description:
      'Triage anomalies, reconciliation breaks, and policy breaches requiring review.',
    plannedCapabilities: [
      'Prioritized exception queue by severity and financial impact',
      'Automated grouping of related anomalies',
      'Escalation and assignment to root-cause investigations',
    ],
  },
  {
    id: 'investigations',
    label: 'Investigations',
    path: '/investigations',
    icon: SearchCheck,
    section: 'operations',
    description:
      'Trace underlying systemic causes behind recurring financial exceptions with AI assistance.',
    plannedCapabilities: [
      'Structured root-cause hypothesis and evidence timeline',
      'Cross-transaction pattern correlation',
      'Remediation tracking and closure sign-off',
    ],
  },
  {
    id: 'policy-centre',
    label: 'Policy Centre',
    path: '/policy-centre',
    icon: ShieldCheck,
    section: 'governance',
    description:
      'Define and version financial control rules, thresholds, and compliance policies.',
    plannedCapabilities: [
      'Configurable control rules and tolerance thresholds',
      'Policy versioning and effective-date management',
      'Rule coverage mapping against transaction categories',
    ],
  },
  {
    id: 'reports',
    label: 'Reports',
    path: '/reports',
    icon: BarChart3,
    section: 'governance',
    description:
      'Generate audit-ready control summaries, exception trends, and resolution reports.',
    plannedCapabilities: [
      'Periodic financial control and audit packages',
      'Root-cause category breakdowns and SLA metrics',
      'Exportable compliance and stakeholder summaries',
    ],
  },
  {
    id: 'administration',
    label: 'Administration',
    path: '/administration',
    icon: Settings,
    section: 'governance',
    description:
      'Manage workspace configuration, roles, audit preferences, and environment settings.',
    plannedCapabilities: [
      'Workspace profile and organizational settings',
      'Role-based access structure and permissions',
      'System audit trail and retention configuration',
    ],
  },
] as const

export function findNavItemByPath(pathname: string): NavItem | undefined {
  return NAVIGATION_ITEMS.find(
    (item) => pathname === item.path || pathname.startsWith(`${item.path}/`),
  )
}
