import type { FinancialDocumentType } from '../../types/imports'
import type {
  ChangeSetStatus,
  DocumentLinkStatus,
  DocumentLinkType,
  VendorResolutionStatus,
} from '../../types/transactions'

export function formatDocTypeLabel(docType: FinancialDocumentType): string {
  switch (docType) {
    case 'purchase_order':
      return 'Purchase Order'
    case 'goods_receipt':
      return 'Goods Receipt'
    case 'invoice':
      return 'Invoice'
    case 'payment':
      return 'Payment'
  }
}

export function formatLinkTypeLabel(linkType: DocumentLinkType): string {
  switch (linkType) {
    case 'gr_to_po':
      return 'Goods Receipt → PO'
    case 'invoice_to_po':
      return 'Invoice → PO'
    case 'invoice_to_gr':
      return 'Invoice ↔ Goods Receipt'
    case 'payment_to_invoice':
      return 'Payment → Invoice'
  }
}

export function formatAmount(amount: string | null, currency: string | null): string {
  if (amount === null || amount === undefined || amount === '') {
    return '—'
  }
  const num = Number(amount)
  if (!Number.isFinite(num)) {
    return currency ? `${currency} ${amount}` : amount
  }
  const formatted = num.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
  return currency ? `${currency} ${formatted}` : formatted
}

export function getLinkStatusBadge(status: DocumentLinkStatus): {
  label: string
  variant: 'success' | 'warning' | 'danger' | 'neutral' | 'info'
} {
  switch (status) {
    case 'matched':
      return { label: 'Matched', variant: 'success' }
    case 'manually_linked':
      return { label: 'Manually Linked', variant: 'info' }
    case 'unmatched':
      return { label: 'Unmatched', variant: 'warning' }
    case 'ambiguous':
      return { label: 'Ambiguous', variant: 'danger' }
    case 'not_applicable':
      return { label: 'N/A', variant: 'neutral' }
  }
}

export function getChangeSetStatusBadge(status: ChangeSetStatus): {
  label: string
  variant: 'success' | 'warning' | 'danger'
} {
  switch (status) {
    case 'pending':
      return { label: 'Pending Review', variant: 'warning' }
    case 'accepted':
      return { label: 'Accepted', variant: 'success' }
    case 'rejected':
      return { label: 'Rejected', variant: 'danger' }
  }
}

export function getVendorCaseStatusBadge(status: VendorResolutionStatus): {
  label: string
  variant: 'success' | 'warning' | 'danger'
} {
  switch (status) {
    case 'pending':
      return { label: 'Pending', variant: 'warning' }
    case 'resolved':
      return { label: 'Resolved', variant: 'success' }
    case 'rejected':
      return { label: 'Rejected', variant: 'danger' }
  }
}
