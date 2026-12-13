import type { LucideIcon } from 'lucide-react'

export type ExceptionSeverity = 'Critical' | 'High' | 'Medium' | 'Low'

export type ExceptionStatus =
  | 'Open'
  | 'Under Review'
  | 'Escalated'
  | 'Resolved'

export type InvestigationStatus =
  | 'In Progress'
  | 'Root Cause Identified'
  | 'Awaiting Sign-off'

export interface KpiSummaryItem {
  id: string
  label: string
  value: string
  delta: string
  deltaTone: 'positive' | 'negative' | 'neutral'
  subtitle: string
  icon: LucideIcon
}

export interface RecentExceptionRow {
  id: string
  supplier: string
  invoiceNumber: string
  discrepancyType: string
  amount: string
  severity: ExceptionSeverity
  status: ExceptionStatus
}

export interface RecentInvestigationItem {
  id: string
  title: string
  assignedAnalyst: string
  status: InvestigationStatus
  lastUpdated: string
  linkedExceptions: number
}

export interface DiscrepancyDistributionItem {
  type: string
  count: number
  percentage: number
  strokeColor: string
  dotClass: string
  barClass: string
}

export interface ActivityItem {
  id: string
  actor: string
  action: string
  target: string
  timestamp: string
  category: 'exception' | 'investigation' | 'import' | 'policy'
}
