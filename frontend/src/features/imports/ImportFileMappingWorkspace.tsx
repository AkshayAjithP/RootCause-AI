import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Columns3,
  Save,
  Table2,
} from 'lucide-react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState } from '../../components/ui/ErrorState'
import { LoadingState } from '../../components/ui/LoadingState'
import { ApiClientError } from '../../lib/apiClient'
import { importsApi } from '../../lib/importsApi'
import type {
  CanonicalFieldSpec,
  DecimalFormatHint,
  HeaderConfidence,
  NormalizedFilePreview,
  ParsedFilePreview,
  SavedFileMapping,
} from '../../types/imports'
import { formatDocumentType } from './importFormatters'

interface ImportFileMappingWorkspaceProps {
  workspaceId: string
  batchId: string
  fileId: string
  canEditMapping: boolean
  onBackToBatch: () => void
}

function getHeaderConfidenceBadge(confidence: HeaderConfidence): {
  label: string
  variant: 'success' | 'warning' | 'danger' | 'neutral'
} {
  switch (confidence) {
    case 'high':
      return { label: 'High Confidence', variant: 'success' }
    case 'medium':
      return { label: 'Medium Confidence', variant: 'warning' }
    case 'low':
      return { label: 'Low Confidence', variant: 'danger' }
    case 'none':
      return { label: 'No Header Detected', variant: 'neutral' }
  }
}

function buildInitialSourceToCanonical(
  preview: ParsedFilePreview,
): Record<string, string> {
  const result: Record<string, string> = {}
  if (preview.saved_mapping) {
    for (const [canonical, sourceCol] of Object.entries(
      preview.saved_mapping.field_mappings,
    )) {
      result[sourceCol] = canonical
    }
    return result
  }
  for (const s of preview.suggestions) {
    if (s.suggested_canonical_field && !s.requires_confirmation) {
      result[s.source_column] = s.suggested_canonical_field
    }
  }
  return result
}

export function ImportFileMappingWorkspace({
  workspaceId,
  fileId,
  canEditMapping,
  onBackToBatch,
}: ImportFileMappingWorkspaceProps) {
  const [parseParams, setParseParams] = useState<{
    worksheet_name?: string | null
    header_row_number?: number | null
    delimiter?: ',' | ';' | '\t' | null
  }>({})

  const [fetchState, setFetchState] = useState<{
    loadedKey: string | null
    preview: ParsedFilePreview | null
    errorMessage: string | null
  }>({
    loadedKey: null,
    preview: null,
    errorMessage: null,
  })

  const [sourceToCanonical, setSourceToCanonical] = useState<
    Record<string, string>
  >({})
  const [headerInput, setHeaderInput] = useState('1')
  const [selectedTemplateId, setSelectedTemplateId] = useState('')
  const [saveAsTemplate, setSaveAsTemplate] = useState(false)
  const [templateName, setTemplateName] = useState('')
  const [setAsDefault, setSetAsDefault] = useState(false)
  const [previewMode, setPreviewMode] = useState<'raw' | 'mapped' | 'normalized'>('raw')
  const [dateFormatHint, setDateFormatHint] = useState<string>('')
  const [decimalFormatHint, setDecimalFormatHint] = useState<DecimalFormatHint>('auto')
  const [normState, setNormState] = useState<{
    loadedKey: string | null
    data: NormalizedFilePreview | null
    error: string | null
  }>({
    loadedKey: null,
    data: null,
    error: null,
  })
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedResult, setSavedResult] = useState<SavedFileMapping | null>(null)

  const requestSeqRef = useRef(0)
  const normSeqRef = useRef(0)
  const requestKey = `${workspaceId}|${fileId}|${JSON.stringify(parseParams)}`
  const isLoading = fetchState.loadedKey !== requestKey
  const normKey = `${workspaceId}|${fileId}|${savedResult?.id ?? ''}|${dateFormatHint}|${decimalFormatHint}`
  const isNormLoading = previewMode === 'normalized' && savedResult !== null && normState.loadedKey !== normKey

  useEffect(() => {
    const seq = ++requestSeqRef.current
    const controller = new AbortController()

    importsApi
      .parseFile(fileId, parseParams, { signal: controller.signal })
      .then((res) => {
        if (seq !== requestSeqRef.current) {
          return
        }
        setFetchState({
          loadedKey: requestKey,
          preview: res,
          errorMessage: null,
        })
        setSourceToCanonical(buildInitialSourceToCanonical(res))
        setHeaderInput(
          String(res.header_detection.selected_row_number ?? 1),
        )
        setSavedResult(res.saved_mapping)
        setSaveError(null)
      })
      .catch((err) => {
        if (seq !== requestSeqRef.current || controller.signal.aborted) {
          return
        }
        setFetchState({
          loadedKey: requestKey,
          preview: null,
          errorMessage:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to parse uploaded file.',
        })
      })

    return () => controller.abort()
  }, [workspaceId, fileId, parseParams, requestKey])

  useEffect(() => {
    if (previewMode !== 'normalized' || !savedResult) {
      return
    }
    const seq = ++normSeqRef.current
    const controller = new AbortController()

    importsApi
      .normalizeFilePreview(
        fileId,
        {
          date_format: dateFormatHint || null,
          decimal_format: decimalFormatHint,
        },
        { signal: controller.signal },
      )
      .then((res) => {
        if (seq !== normSeqRef.current) {
          return
        }
        setNormState({
          loadedKey: normKey,
          data: res,
          error: null,
        })
      })
      .catch((err) => {
        if (seq !== normSeqRef.current || controller.signal.aborted) {
          return
        }
        setNormState({
          loadedKey: normKey,
          data: null,
          error:
            err instanceof ApiClientError
              ? err.message
              : 'Unable to load normalized preview.',
        })
      })

    return () => controller.abort()
  }, [previewMode, savedResult, fileId, dateFormatHint, decimalFormatHint, normKey])

  const preview = fetchState.preview

  const canonicalToSource = useMemo(() => {
    const inverted: Record<string, string> = {}
    for (const [sourceCol, canonical] of Object.entries(sourceToCanonical)) {
      if (canonical) {
        inverted[canonical] = sourceCol
      }
    }
    return inverted
  }, [sourceToCanonical])

  const mappedCanonicalFields = useMemo(
    () => Object.keys(canonicalToSource),
    [canonicalToSource],
  )

  const headerFields = useMemo(
    () =>
      preview?.canonical_fields.filter((f) => f.level === 'header') ?? [],
    [preview],
  )
  const lineFields = useMemo(
    () =>
      preview?.canonical_fields.filter((f) => f.level === 'line') ?? [],
    [preview],
  )

  if (isLoading) {
    return <LoadingState title="Parsing file and detecting columns..." />
  }

  if (fetchState.errorMessage || !preview) {
    return (
      <div className="space-y-4">
        <Button type="button" variant="secondary" size="sm" onClick={onBackToBatch}>
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back to Batch Details
        </Button>
        <ErrorState
          title="File parsing failed"
          description={fetchState.errorMessage ?? 'Unable to load file preview.'}
        />
      </div>
    )
  }

  const headerBadge = getHeaderConfidenceBadge(preview.header_detection.confidence)
  const suggestionByCol = Object.fromEntries(
    preview.suggestions.map((s) => [s.source_column, s]),
  )

  const handleApplyTemplate = (templateId: string) => {
    setSelectedTemplateId(templateId)
    const match = preview.matching_templates.find(
      (c) => c.template.id === templateId,
    )
    if (!match) {
      return
    }
    const available = new Set(preview.columns.map((c) => c.display_name))
    const nextMap: Record<string, string> = {}
    for (const [canonical, sourceCol] of Object.entries(
      match.template.field_mappings,
    )) {
      if (available.has(sourceCol)) {
        nextMap[sourceCol] = canonical
      }
    }
    setSourceToCanonical(nextMap)
    setSaveError(null)
  }

  const handleCanonicalChange = (sourceCol: string, nextCanonical: string) => {
    setSaveError(null)
    setSavedResult(null)
    setSourceToCanonical((prev) => {
      const updated = { ...prev }
      if (!nextCanonical) {
        delete updated[sourceCol]
        return updated
      }
      // Prevent duplicate assignment to the same canonical field
      for (const [existingCol, assigned] of Object.entries(updated)) {
        if (assigned === nextCanonical && existingCol !== sourceCol) {
          delete updated[existingCol]
        }
      }
      updated[sourceCol] = nextCanonical
      return updated
    })
  }

  const handleSaveMapping = async () => {
    setSaveError(null)
    if (saveAsTemplate && !templateName.trim()) {
      setSaveError('Enter a template name to save as a reusable template.')
      return
    }

    const headerRowNum = Number.parseInt(headerInput, 10)
    if (!Number.isFinite(headerRowNum) || headerRowNum < 1) {
      setSaveError('Header row number must be >= 1.')
      return
    }

    setIsSaving(true)
    try {
      const res = await importsApi.saveFileMapping(fileId, {
        column_mapping_id: selectedTemplateId || preview.saved_mapping?.id || null,
        save_as_template_name: saveAsTemplate ? templateName.trim() : null,
        is_default: saveAsTemplate ? setAsDefault : false,
        worksheet_name: preview.selected_worksheet,
        header_row_number: headerRowNum,
        delimiter: (preview.delimiter as ',' | ';' | '\t' | null) ?? null,
        field_mappings: canonicalToSource,
      })
      setSavedResult(res)
      setPreviewMode('mapped')
      if (saveAsTemplate) {
        setSaveAsTemplate(false)
        setTemplateName('')
        setSetAsDefault(false)
      }
    } catch (err) {
      setSaveError(
        err instanceof ApiClientError
          ? err.message
          : 'Failed to save column mapping.',
      )
    } finally {
      setIsSaving(false)
    }
  }

  const formatFieldOptionLabel = (spec: CanonicalFieldSpec) => {
    if (spec.required_mode === 'always') {
      return `${spec.label} (Required)`
    }
    if (spec.required_mode === 'when_line_mapped') {
      return `${spec.label} (Req. if line-level)`
    }
    return `${spec.label} (Optional)`
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button type="button" variant="secondary" size="sm" onClick={onBackToBatch}>
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back to Batch Details
        </Button>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="neutral">
            {formatDocumentType(preview.document_type)}
          </Badge>
          <Badge variant="info">{preview.format.toUpperCase()}</Badge>
          {savedResult && (
            <Badge variant="success">
              {savedResult.is_template
                ? `Template: ${savedResult.template_name}`
                : 'File Mapping Saved'}
            </Badge>
          )}
        </div>
      </div>

      {/* File & Source Controls */}
      <Card className="space-y-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-ink dark:text-slate-100">
              {preview.original_filename}
            </h2>
            <p className="text-xs text-ink-secondary dark:text-slate-400">
              {preview.total_data_rows} data row(s) detected ·{' '}
              {preview.columns.length} column(s)
              {preview.encoding ? ` · Encoding: ${preview.encoding}` : ''}
              {preview.delimiter
                ? ` · Delimiter: ${preview.delimiter === '\t' ? 'TAB' : preview.delimiter}`
                : ''}
            </p>
          </div>
          <Badge variant={headerBadge.variant}>{headerBadge.label}</Badge>
        </div>

        <p className="text-xs text-ink-secondary dark:text-slate-400">
          {preview.header_detection.reason}
        </p>

        <div className="grid grid-cols-1 gap-3 border-t border-sand pt-4 dark:border-slate-800 md:grid-cols-3">
          {preview.format === 'xlsx' && preview.worksheets.length > 0 && (
            <div>
              <label
                htmlFor="mapping-worksheet-select"
                className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
              >
                Excel Worksheet
              </label>
              <select
                id="mapping-worksheet-select"
                value={preview.selected_worksheet ?? ''}
                onChange={(e) =>
                  setParseParams((prev) => ({
                    ...prev,
                    worksheet_name: e.target.value,
                    header_row_number: null,
                  }))
                }
                className="w-full rounded-lg border border-sand bg-surface px-3 py-1.5 text-sm text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                {preview.worksheets.map((ws) => (
                  <option key={ws.name} value={ws.name}>
                    {ws.name}
                    {ws.is_hidden ? ' (Hidden)' : ''}
                    {ws.is_empty ? ' (Empty)' : ''}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label
              htmlFor="mapping-header-row-input"
              className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
            >
              Header Row Number
            </label>
            <div className="flex gap-2">
              <input
                id="mapping-header-row-input"
                type="number"
                min={1}
                max={1000}
                value={headerInput}
                onChange={(e) => setHeaderInput(e.target.value)}
                className="w-28 rounded-lg border border-sand bg-surface px-3 py-1.5 text-sm text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  const parsedNum = Number.parseInt(headerInput, 10)
                  if (Number.isFinite(parsedNum) && parsedNum >= 1) {
                    setParseParams((prev) => ({
                      ...prev,
                      header_row_number: parsedNum,
                    }))
                  }
                }}
              >
                Apply Row
              </Button>
            </div>
          </div>

          {preview.matching_templates.length > 0 && (
            <div>
              <label
                htmlFor="mapping-template-select"
                className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
              >
                Matching Saved Templates
              </label>
              <select
                id="mapping-template-select"
                value={selectedTemplateId}
                disabled={!canEditMapping}
                onChange={(e) => handleApplyTemplate(e.target.value)}
                className="w-full rounded-lg border border-sand bg-surface px-3 py-1.5 text-sm text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                <option value="">Select a saved template...</option>
                {preview.matching_templates.map((cand) => (
                  <option key={cand.template.id} value={cand.template.id}>
                    {cand.template.name} (
                    {Math.round(cand.similarity_score * 100)}% match)
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </Card>

      {/* Parser Warnings */}
      {preview.warnings.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <div className="mb-1 flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            Parser Warnings ({preview.warnings.length})
          </div>
          <ul className="list-disc space-y-0.5 pl-5">
            {preview.warnings.slice(0, 8).map((w, idx) => (
              <li key={`${w.code}-${idx}`}>
                {w.message}
                {w.source_row_number ? ` (Row ${w.source_row_number})` : ''}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Column Mapping Editor */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Columns3 className="h-4 w-4 text-accent" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
              Column Mapping ({Object.keys(canonicalToSource).length} mapped /{' '}
              {preview.columns.length} columns)
            </h3>
          </div>
          {!canEditMapping && (
            <Badge variant="neutral">Read-Only (Reviewer)</Badge>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-sand text-left text-sm dark:divide-slate-800">
            <thead>
              <tr className="text-xs font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                <th className="py-2 pr-4">Source Column</th>
                <th className="py-2 pr-4">Sample Values</th>
                <th className="py-2 pr-4">Suggestion</th>
                <th className="py-2">Canonical Financial Field</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
              {preview.columns.map((col) => {
                const suggestion = suggestionByCol[col.display_name]
                const assigned = sourceToCanonical[col.display_name] ?? ''
                return (
                  <tr key={`${col.position}-${col.display_name}`}>
                    <td className="py-2.5 pr-4">
                      <div className="font-medium text-ink dark:text-slate-100">
                        {col.display_name}
                      </div>
                      {(col.is_duplicate_header || col.is_blank_header) && (
                        <span className="text-[11px] text-amber-700 dark:text-amber-300">
                          {col.is_blank_header ? 'Blank header' : 'Duplicate header'}
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-4 text-xs text-ink-secondary dark:text-slate-400">
                      {col.sample_values.filter(Boolean).slice(0, 2).join(', ') ||
                        '—'}
                    </td>
                    <td className="py-2.5 pr-4">
                      {suggestion?.match_method === 'ambiguous' ? (
                        <Badge variant="warning">Needs Confirmation</Badge>
                      ) : suggestion?.requires_confirmation ? (
                        <Badge variant="warning">Low Confidence</Badge>
                      ) : suggestion?.suggested_canonical_field ? (
                        <Badge variant="info">
                          {suggestion.match_method.replace('_', ' ')}
                        </Badge>
                      ) : (
                        <Badge variant="neutral">Unmapped</Badge>
                      )}
                    </td>
                    <td className="py-2.5">
                      <select
                        aria-label={`Map ${col.display_name}`}
                        value={assigned}
                        disabled={!canEditMapping || isSaving}
                        onChange={(e) =>
                          handleCanonicalChange(col.display_name, e.target.value)
                        }
                        className="w-full min-w-[220px] rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                      >
                        <option value="">-- Leave Unmapped --</option>
                        <optgroup label="Header Fields">
                          {headerFields.map((spec) => (
                            <option key={spec.name} value={spec.name}>
                              {formatFieldOptionLabel(spec)}
                            </option>
                          ))}
                        </optgroup>
                        {lineFields.length > 0 && (
                          <optgroup label="Line-Level Fields">
                            {lineFields.map((spec) => (
                              <option key={spec.name} value={spec.name}>
                                {formatFieldOptionLabel(spec)}
                              </option>
                            ))}
                          </optgroup>
                        )}
                      </select>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        {canEditMapping && (
          <div className="space-y-3 border-t border-sand pt-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 text-xs font-medium text-ink dark:text-slate-200">
                <input
                  type="checkbox"
                  checked={saveAsTemplate}
                  onChange={(e) => setSaveAsTemplate(e.target.checked)}
                />
                Save as reusable template
              </label>

              {saveAsTemplate && (
                <>
                  <input
                    type="text"
                    placeholder="Template name (e.g. NetSuite Invoice)"
                    aria-label="Template name"
                    value={templateName}
                    onChange={(e) => setTemplateName(e.target.value)}
                    className="w-64 rounded-lg border border-sand bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                  />
                  <label className="flex items-center gap-2 text-xs text-ink-secondary dark:text-slate-300">
                    <input
                      type="checkbox"
                      checked={setAsDefault}
                      onChange={(e) => setSetAsDefault(e.target.checked)}
                    />
                    Set as default for {formatDocumentType(preview.document_type)}
                  </label>
                </>
              )}
            </div>

            {saveError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200"
              >
                {saveError}
              </div>
            )}

            {savedResult && !saveError && (
              <div
                role="status"
                className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-xs text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Mapping saved ({Object.keys(savedResult.field_mappings).length}{' '}
                  mapped fields, {savedResult.unmapped_columns.length} unmapped
                  preserved).
                </span>
              </div>
            )}

            <div className="flex justify-end">
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={isSaving}
                onClick={() => void handleSaveMapping()}
                className="gap-1.5"
              >
                <Save className="h-4 w-4" aria-hidden="true" />
                {isSaving ? 'Saving Mapping...' : 'Save Mapping'}
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* Parsed & Mapped Preview */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Table2 className="h-4 w-4 text-accent" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-ink dark:text-slate-100">
              Data Preview (First {preview.preview_rows.length} of{' '}
              {preview.total_data_rows} rows)
            </h3>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Button
              type="button"
              variant={previewMode === 'raw' ? 'primary' : 'secondary'}
              size="sm"
              onClick={() => setPreviewMode('raw')}
            >
              Raw Parsed Preview
            </Button>
            <Button
              type="button"
              variant={previewMode === 'mapped' ? 'primary' : 'secondary'}
              size="sm"
              disabled={mappedCanonicalFields.length === 0}
              onClick={() => setPreviewMode('mapped')}
            >
              Mapped Preview
            </Button>
            <Button
              type="button"
              variant={previewMode === 'normalized' ? 'primary' : 'secondary'}
              size="sm"
              disabled={!savedResult}
              onClick={() => setPreviewMode('normalized')}
            >
              Normalized Preview
            </Button>
          </div>
        </div>

        {previewMode === 'normalized' ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-sand bg-surface-alt/40 p-3 dark:border-slate-800 dark:bg-slate-900/40 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="norm-date-format-select"
                  className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
                >
                  Date Format Hint
                </label>
                <select
                  id="norm-date-format-select"
                  value={dateFormatHint}
                  onChange={(e) => setDateFormatHint(e.target.value)}
                  className="w-full rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                >
                  <option value="">Auto-detect (rejects ambiguous DD/MM vs MM/DD)</option>
                  <option value="%d/%m/%Y">DD/MM/YYYY (%d/%m/%Y)</option>
                  <option value="%m/%d/%Y">MM/DD/YYYY (%m/%d/%Y)</option>
                  <option value="%Y-%m-%d">YYYY-MM-DD (%Y-%m-%d)</option>
                  <option value="%d.%m.%Y">DD.MM.YYYY (%d.%m.%Y)</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="norm-decimal-format-select"
                  className="mb-1 block text-xs font-medium text-ink dark:text-slate-200"
                >
                  Decimal Format Hint
                </label>
                <select
                  id="norm-decimal-format-select"
                  value={decimalFormatHint}
                  onChange={(e) =>
                    setDecimalFormatHint(e.target.value as DecimalFormatHint)
                  }
                  className="w-full rounded-lg border border-sand bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                >
                  <option value="auto">Auto-detect (flags ambiguous 3-digit separators)</option>
                  <option value="dot_decimal">Dot Decimal (1,234.56)</option>
                  <option value="comma_decimal">Comma Decimal (1.234,56)</option>
                </select>
              </div>
            </div>

            {isNormLoading ? (
              <LoadingState title="Running deterministic normalization preview..." />
            ) : normState.error ? (
              <ErrorState title="Normalization preview failed" description={normState.error} />
            ) : normState.data ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="success">
                    {normState.data.normalized_row_count} Normalized
                  </Badge>
                  <Badge variant={normState.data.failed_row_count > 0 ? 'warning' : 'neutral'}>
                    {normState.data.failed_row_count} Row(s) with Issues
                  </Badge>
                  {normState.data.field_issue_count > 0 && (
                    <Badge variant="danger">
                      {normState.data.field_issue_count} Field Issue(s)
                    </Badge>
                  )}
                </div>

                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-sand text-left text-xs dark:divide-slate-800">
                    <thead>
                      <tr className="font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                        <th className="py-2 pr-3">Row #</th>
                        <th className="py-2 pr-3">Row Status</th>
                        {normState.data.mapped_fields.map((field) => (
                          <th key={field} className="py-2 pr-3">
                            {field} (Raw → Normalized)
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
                      {normState.data.rows.map((row) => {
                        const byField = Object.fromEntries(
                          row.fields.map((f) => [f.canonical_field, f]),
                        )
                        return (
                          <tr key={row.source_row_number}>
                            <td className="py-2 pr-3 font-mono text-ink-muted dark:text-slate-400">
                              {row.source_row_number}
                            </td>
                            <td className="py-2 pr-3">
                              <Badge variant={row.status === 'normalized' ? 'success' : 'danger'}>
                                {row.status === 'normalized' ? 'Ready' : `${row.issue_count} Issue(s)`}
                              </Badge>
                            </td>
                            {normState.data!.mapped_fields.map((field) => {
                              const cell = byField[field]
                              if (!cell) {
                                return (
                                  <td key={field} className="py-2 pr-3 text-ink-muted">
                                    —
                                  </td>
                                )
                              }
                              const isIssue = cell.status === 'error' || cell.status === 'ambiguous'
                              return (
                                <td key={field} className="max-w-[240px] py-2 pr-3 align-top">
                                  <div className="text-[11px] text-ink-muted dark:text-slate-400">
                                    Raw: {cell.raw_value ?? '—'}
                                  </div>
                                  {isIssue ? (
                                    <div className="mt-0.5 font-medium text-rose-700 dark:text-rose-300">
                                      {cell.error_code}: {cell.error_message}
                                    </div>
                                  ) : (
                                    <div className="mt-0.5 font-medium text-ink dark:text-slate-100">
                                      {cell.normalized_value !== null && cell.normalized_value !== undefined
                                        ? String(cell.normalized_value)
                                        : '—'}
                                    </div>
                                  )}
                                </td>
                              )
                            })}
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}
          </div>
        ) : preview.preview_rows.length === 0 ? (
          <p className="text-xs text-ink-secondary dark:text-slate-400">
            No data rows available to preview.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-sand text-left text-xs dark:divide-slate-800">
              <thead>
                <tr className="font-medium uppercase tracking-wide text-ink-muted dark:text-slate-400">
                  <th className="py-2 pr-3">Row #</th>
                  {previewMode === 'raw'
                    ? preview.columns.map((c) => (
                        <th key={c.position} className="py-2 pr-3">
                          {c.display_name}
                        </th>
                      ))
                    : mappedCanonicalFields.map((canonical) => (
                        <th key={canonical} className="py-2 pr-3">
                          {canonical}
                        </th>
                      ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-sand/70 dark:divide-slate-800/70">
                {preview.preview_rows.map((row) => (
                  <tr key={row.source_row_number}>
                    <td className="py-2 pr-3 font-mono text-ink-muted dark:text-slate-400">
                      {row.source_row_number}
                    </td>
                    {previewMode === 'raw'
                      ? preview.columns.map((c) => (
                          <td
                            key={c.position}
                            className="max-w-[200px] truncate py-2 pr-3 text-ink dark:text-slate-200"
                          >
                            {row.cells[c.display_name] ?? '—'}
                          </td>
                        ))
                      : mappedCanonicalFields.map((canonical) => (
                          <td
                            key={canonical}
                            className="max-w-[200px] truncate py-2 pr-3 text-ink dark:text-slate-200"
                          >
                            {row.cells[canonicalToSource[canonical]] ?? '—'}
                          </td>
                        ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
