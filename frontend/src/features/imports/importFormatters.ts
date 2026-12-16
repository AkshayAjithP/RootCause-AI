import type { FinancialDocumentType, ImportBatchStatus } from '../../types/imports'

export const DOCUMENT_TYPE_OPTIONS: ReadonlyArray<{
  value: FinancialDocumentType
  label: string
}> = [
  { value: 'purchase_order', label: 'Purchase Orders' },
  { value: 'goods_receipt', label: 'Goods Receipts' },
  { value: 'invoice', label: 'Invoices & Credit Notes' },
  { value: 'payment', label: 'Payments' },
]

export function formatDocumentType(docType: FinancialDocumentType): string {
  const match = DOCUMENT_TYPE_OPTIONS.find((opt) => opt.value === docType)
  return match ? match.label : docType
}

export function getBatchStatusBadge(status: ImportBatchStatus): {
  label: string
  variant: 'neutral' | 'info' | 'success' | 'warning' | 'danger'
} {
  switch (status) {
    case 'pending':
      return { label: 'Uploaded (Pending)', variant: 'neutral' }
    case 'validating':
      return { label: 'Validating', variant: 'info' }
    case 'validated':
      return { label: 'Validated', variant: 'info' }
    case 'importing':
      return { label: 'Importing', variant: 'info' }
    case 'completed':
      return { label: 'Completed', variant: 'success' }
    case 'completed_with_errors':
      return { label: 'Completed with Errors', variant: 'warning' }
    case 'failed':
      return { label: 'Failed', variant: 'danger' }
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  const kb = bytes / 1024
  if (kb < 1024) {
    return `${kb.toFixed(1)} KB`
  }
  const mb = kb / 1024
  return `${mb.toFixed(2)} MB`
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return iso
  }
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
