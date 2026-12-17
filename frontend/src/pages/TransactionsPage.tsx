import { useMemo } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeftRight,
  Building2,
  FileDiff,
  GitMerge,
  UserCheck,
} from 'lucide-react'
import { PageShell } from '../components/layout/PageShell'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { ErrorState } from '../components/ui/ErrorState'
import { ChangeSetsPanel } from '../features/transactions/ChangeSetsPanel'
import { RelationshipsPanel } from '../features/transactions/RelationshipsPanel'
import { TransactionDetailView } from '../features/transactions/TransactionDetailView'
import { TransactionLedgerPanel } from '../features/transactions/TransactionLedgerPanel'
import { VendorResolutionPanel } from '../features/transactions/VendorResolutionPanel'
import { VendorsPanel } from '../features/transactions/VendorsPanel'
import { useAuth } from '../hooks/useAuth'
import type { FinancialDocumentType } from '../types/imports'

type TransactionsTabId =
  | 'ledger'
  | 'vendor-resolutions'
  | 'change-sets'
  | 'relationships'
  | 'vendors'

const VALID_TABS: TransactionsTabId[] = [
  'ledger',
  'vendor-resolutions',
  'change-sets',
  'relationships',
  'vendors',
]

const VALID_DOC_TYPES: FinancialDocumentType[] = [
  'purchase_order',
  'goods_receipt',
  'invoice',
  'payment',
]

export function TransactionsPage() {
  const { activeMembership } = useAuth()
  const navigate = useNavigate()
  const { documentType, documentId } = useParams<{
    documentType?: string
    documentId?: string
  }>()
  const [searchParams, setSearchParams] = useSearchParams()

  const workspaceId = activeMembership?.workspace_id ?? ''
  const canMutate =
    activeMembership?.role === 'workspace_admin' ||
    activeMembership?.role === 'analyst'

  const rawTab = searchParams.get('tab') as TransactionsTabId | null
  const activeTab: TransactionsTabId =
    rawTab && VALID_TABS.includes(rawTab) ? rawTab : 'ledger'

  const tabs = useMemo(
    () => [
      { id: 'ledger' as const, label: 'Transaction Ledger', icon: ArrowLeftRight },
      {
        id: 'vendor-resolutions' as const,
        label: 'Vendor Resolution',
        icon: UserCheck,
      },
      { id: 'change-sets' as const, label: 'Change Sets', icon: FileDiff },
      { id: 'relationships' as const, label: 'Relationships', icon: GitMerge },
      { id: 'vendors' as const, label: 'Vendors', icon: Building2 },
    ],
    [],
  )

  const parsedDocType =
    documentType && VALID_DOC_TYPES.includes(documentType as FinancialDocumentType)
      ? (documentType as FinancialDocumentType)
      : null

  if (!workspaceId) {
    return null
  }

  return (
    <PageShell
      title="Transactions"
      description="Inspect committed financial documents, resolve vendor ambiguities, review change sets, and manage document relationships."
      actions={
        !canMutate ? <Badge variant="neutral">Read-Only (Reviewer)</Badge> : undefined
      }
    >
      {documentType && !parsedDocType ? (
        <div className="space-y-4">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => navigate('/transactions')}
          >
            Back to Ledger
          </Button>
          <ErrorState
            title="Unsupported document type"
            description={`"${documentType}" is not a valid financial document type.`}
          />
        </div>
      ) : parsedDocType && documentId ? (
        <TransactionDetailView
          workspaceId={workspaceId}
          documentType={parsedDocType}
          documentId={documentId}
          onBack={() => navigate('/transactions')}
          onNavigateDocument={(docType, docId) =>
            navigate(`/transactions/${docType}/${docId}`)
          }
        />
      ) : (
        <div className="space-y-6">
          <div
            role="tablist"
            aria-label="Transaction management sections"
            className="flex flex-wrap gap-1 border-b border-sand dark:border-slate-700 pb-2"
          >
            {tabs.map((tab) => {
              const Icon = tab.icon
              const isActive = tab.id === activeTab
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setSearchParams({ tab: tab.id })}
                  className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-accent text-white dark:bg-indigo-500'
                      : 'text-ink-secondary dark:text-slate-300 hover:bg-surface-alt dark:bg-slate-800 hover:text-ink dark:text-slate-100'
                  }`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  {tab.label}
                </button>
              )
            })}
          </div>

          {activeTab === 'ledger' && (
            <TransactionLedgerPanel
              key={workspaceId}
              workspaceId={workspaceId}
              onSelectTransaction={(docType, docId) =>
                navigate(`/transactions/${docType}/${docId}`)
              }
            />
          )}
          {activeTab === 'vendor-resolutions' && (
            <VendorResolutionPanel
              key={workspaceId}
              workspaceId={workspaceId}
              canMutate={canMutate}
            />
          )}
          {activeTab === 'change-sets' && (
            <ChangeSetsPanel
              key={workspaceId}
              workspaceId={workspaceId}
              canMutate={canMutate}
            />
          )}
          {activeTab === 'relationships' && (
            <RelationshipsPanel
              key={workspaceId}
              workspaceId={workspaceId}
              canMutate={canMutate}
              onNavigateDocument={(docType, docId) =>
                navigate(`/transactions/${docType}/${docId}`)
              }
            />
          )}
          {activeTab === 'vendors' && (
            <VendorsPanel
              key={workspaceId}
              workspaceId={workspaceId}
              canMutate={canMutate}
            />
          )}
        </div>
      )}
    </PageShell>
  )
}
