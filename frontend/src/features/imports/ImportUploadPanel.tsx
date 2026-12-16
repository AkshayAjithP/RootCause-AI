import { useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  RotateCcw,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ApiClientError } from '../../lib/apiClient'
import {
  MAX_UPLOAD_BATCH_SIZE_BYTES,
  MAX_UPLOAD_FILE_SIZE_BYTES,
  MAX_UPLOAD_FILES_PER_BATCH,
  importsApi,
} from '../../lib/importsApi'
import type { FinancialDocumentType, ImportBatchDetail } from '../../types/imports'
import {
  DOCUMENT_TYPE_OPTIONS,
  formatDocumentType,
  formatFileSize,
  formatTimestamp,
} from './importFormatters'

interface ImportUploadPanelProps {
  onUploadSuccess: (batch: ImportBatchDetail) => void
  onSelectBatch: (batchId: string) => void
}

function validateSelectedFiles(files: File[]): string | null {
  if (files.length === 0) {
    return 'Select at least one .csv or .xlsx file to upload.'
  }
  if (files.length > MAX_UPLOAD_FILES_PER_BATCH) {
    return `A maximum of ${MAX_UPLOAD_FILES_PER_BATCH} files can be uploaded per batch.`
  }
  let totalBytes = 0
  for (const file of files) {
    const lower = file.name.toLowerCase()
    if (!lower.endsWith('.csv') && !lower.endsWith('.xlsx')) {
      return `Unsupported file "${file.name}". Only .csv and .xlsx files are supported.`
    }
    if (file.size === 0) {
      return `File "${file.name}" is empty.`
    }
    if (file.size > MAX_UPLOAD_FILE_SIZE_BYTES) {
      return `File "${file.name}" exceeds the 20 MB per-file limit.`
    }
    totalBytes += file.size
  }
  if (totalBytes > MAX_UPLOAD_BATCH_SIZE_BYTES) {
    return 'Combined file size exceeds the 50 MB per-batch limit.'
  }
  return null
}

export function ImportUploadPanel({
  onUploadSuccess,
  onSelectBatch,
}: ImportUploadPanelProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [documentType, setDocumentType] = useState<FinancialDocumentType>('invoice')
  const [selectedFiles, setSelectedFiles] = useState<File[]>([])
  const [isDragging, setIsDragging] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [errorInfo, setErrorInfo] = useState<{
    message: string
    correlationId: string | null
  } | null>(null)
  const [uploadedBatch, setUploadedBatch] = useState<ImportBatchDetail | null>(null)

  const handleAddFiles = (incoming: FileList | File[] | null) => {
    if (!incoming) {
      return
    }
    const list = Array.from(incoming)
    if (list.length === 0) {
      return
    }
    setErrorInfo(null)
    setUploadedBatch(null)
    setSelectedFiles((prev) => {
      const merged = [...prev, ...list]
      const validationError = validateSelectedFiles(merged)
      if (validationError) {
        setErrorInfo({ message: validationError, correlationId: null })
      }
      return merged
    })
  }

  const handleRemoveFile = (index: number) => {
    setErrorInfo(null)
    setSelectedFiles((prev) => prev.filter((_, idx) => idx !== index))
  }

  const handleSubmit = async () => {
    const validationError = validateSelectedFiles(selectedFiles)
    if (validationError) {
      setErrorInfo({ message: validationError, correlationId: null })
      return
    }

    setIsUploading(true)
    setErrorInfo(null)
    try {
      const batch = await importsApi.uploadBatch(documentType, selectedFiles)
      setUploadedBatch(batch)
      setSelectedFiles([])
      onUploadSuccess(batch)
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorInfo({
          message: err.message,
          correlationId: err.correlationId,
        })
      } else {
        setErrorInfo({
          message: 'Upload failed unexpectedly. Please retry.',
          correlationId: null,
        })
      }
    } finally {
      setIsUploading(false)
    }
  }

  const duplicateFiles =
    uploadedBatch?.files.filter((file) => file.duplicate_warning !== null) ?? []

  return (
    <Card className="space-y-5">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-semibold text-ink dark:text-slate-100">
            New Financial Import
          </h2>
          <p className="text-xs text-ink-secondary dark:text-slate-400">
            Upload up to {MAX_UPLOAD_FILES_PER_BATCH} CSV or Excel (.xlsx) files (max 20 MB/file, 50 MB/batch).
          </p>
        </div>
        <Badge variant="neutral">1 Document Type per Batch</Badge>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div>
          <label
            htmlFor="import-document-type"
            className="mb-1.5 block text-xs font-medium text-ink dark:text-slate-200"
          >
            Document Type
          </label>
          <select
            id="import-document-type"
            value={documentType}
            disabled={isUploading}
            onChange={(e) => {
              setDocumentType(e.target.value as FinancialDocumentType)
              setErrorInfo(null)
            }}
            className="w-full rounded-lg border border-sand bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            {DOCUMENT_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-2">
          <span className="mb-1.5 block text-xs font-medium text-ink dark:text-slate-200">
            Source Files (.csv, .xlsx)
          </span>
          <div
            role="region"
            aria-label="File upload dropzone"
            onDragOver={(e) => {
              e.preventDefault()
              if (!isUploading) {
                setIsDragging(true)
              }
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault()
              setIsDragging(false)
              if (!isUploading) {
                handleAddFiles(e.dataTransfer.files)
              }
            }}
            className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition ${
              isDragging
                ? 'border-accent bg-accent/5 dark:border-indigo-400 dark:bg-indigo-950/30'
                : 'border-sand bg-surface-alt/50 dark:border-slate-700 dark:bg-slate-900/40'
            }`}
          >
            <UploadCloud
              className="mb-2 h-7 w-7 text-ink-muted dark:text-slate-400"
              aria-hidden="true"
            />
            <p className="text-sm font-medium text-ink dark:text-slate-200">
              Drag and drop CSV or Excel files here
            </p>
            <p className="mt-1 text-xs text-ink-secondary dark:text-slate-400">
              Or browse from your computer
            </p>
            <input
              ref={inputRef}
              type="file"
              accept=".csv,.xlsx"
              multiple
              disabled={isUploading}
              className="sr-only"
              aria-label="Choose import files"
              onChange={(e) => {
                handleAddFiles(e.target.files)
                e.target.value = ''
              }}
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="mt-3"
              disabled={isUploading}
              onClick={() => inputRef.current?.click()}
            >
              Browse Files
            </Button>
          </div>
        </div>
      </div>

      {selectedFiles.length > 0 && (
        <div className="space-y-2 rounded-lg border border-sand bg-surface-alt/40 p-3 dark:border-slate-800 dark:bg-slate-900/50">
          <div className="flex items-center justify-between text-xs font-medium text-ink-secondary dark:text-slate-300">
            <span>
              Selected ({selectedFiles.length}{' '}
              {selectedFiles.length === 1 ? 'file' : 'files'}) ·{' '}
              {formatFileSize(selectedFiles.reduce((acc, f) => acc + f.size, 0))}
            </span>
            <button
              type="button"
              disabled={isUploading}
              onClick={() => {
                setSelectedFiles([])
                setErrorInfo(null)
              }}
              className="text-xs text-ink-muted hover:text-ink dark:text-slate-400 dark:hover:text-slate-200"
            >
              Clear all
            </button>
          </div>
          <ul className="divide-y divide-sand/70 dark:divide-slate-800">
            {selectedFiles.map((file, idx) => (
              <li
                key={`${file.name}-${file.size}-${idx}`}
                className="flex items-center justify-between py-2 text-sm"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <FileSpreadsheet
                    className="h-4 w-4 shrink-0 text-accent dark:text-indigo-400"
                    aria-hidden="true"
                  />
                  <span className="truncate font-medium text-ink dark:text-slate-100">
                    {file.name}
                  </span>
                  <span className="shrink-0 text-xs text-ink-muted dark:text-slate-400">
                    {formatFileSize(file.size)}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={isUploading}
                  aria-label={`Remove ${file.name}`}
                  onClick={() => handleRemoveFile(idx)}
                  className="ml-2 rounded p-1 text-ink-muted hover:bg-surface hover:text-rose-600 dark:text-slate-400 dark:hover:bg-slate-800"
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {isUploading && (
        <div role="status" className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-ink-secondary dark:text-slate-300">
            <span>Uploading and verifying file integrity...</span>
            <span>{selectedFiles.length} file(s)</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-surface-alt dark:bg-slate-800">
            <div className="h-full w-2/3 animate-pulse rounded-full bg-accent dark:bg-indigo-500" />
          </div>
        </div>
      )}

      {errorInfo && (
        <div
          role="alert"
          className="flex flex-col gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200 sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <p className="font-medium">{errorInfo.message}</p>
            {errorInfo.correlationId && (
              <p className="mt-0.5 text-xs opacity-80">
                Correlation ID: {errorInfo.correlationId}
              </p>
            )}
          </div>
          {selectedFiles.length > 0 && !isUploading && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void handleSubmit()}
              className="shrink-0 gap-1.5"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry Upload
            </Button>
          )}
        </div>
      )}

      {uploadedBatch && (
        <div className="space-y-3">
          <div
            role="status"
            className="flex flex-col gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-medium">
                  Uploaded {uploadedBatch.file_count} {formatDocumentType(uploadedBatch.document_type)} file(s).
                </p>
                <p className="text-xs opacity-85">
                  Batch status: Uploaded (Pending processing).
                </p>
              </div>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => onSelectBatch(uploadedBatch.id)}
            >
              View Batch Details
            </Button>
          </div>

          {duplicateFiles.length > 0 && (
            <div
              role="alert"
              className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <div className="space-y-1">
                  <p className="font-medium">
                    Duplicate file content detected in this workspace
                  </p>
                  <ul className="space-y-1 text-xs">
                    {duplicateFiles.map((file) => (
                      <li key={file.id}>
                        <span className="font-medium">{file.original_filename}</span>{' '}
                        matches{' '}
                        <span className="font-medium">
                          {file.duplicate_warning?.previous_filename}
                        </span>{' '}
                        uploaded{' '}
                        {file.duplicate_warning
                          ? formatTimestamp(file.duplicate_warning.previous_uploaded_at)
                          : ''}
                        . Upload was allowed; row-level checks will run during import processing.
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="flex justify-end">
        <Button
          type="button"
          variant="primary"
          disabled={isUploading || selectedFiles.length === 0}
          onClick={() => void handleSubmit()}
        >
          {isUploading ? 'Uploading...' : 'Upload Import Batch'}
        </Button>
      </div>
    </Card>
  )
}
