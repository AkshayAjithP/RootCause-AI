import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { FileUp } from 'lucide-react'
import { PageShell } from '../components/layout/PageShell'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { ImportBatchDetailView } from '../features/imports/ImportBatchDetail'
import { ImportBatchHistory } from '../features/imports/ImportBatchHistory'
import { ImportFileMappingWorkspace } from '../features/imports/ImportFileMappingWorkspace'
import { ImportUploadPanel } from '../features/imports/ImportUploadPanel'
import { useAuth } from '../hooks/useAuth'

function WorkspaceDataImportsContent({
  workspaceId,
  canUpload,
  batchId,
  fileId,
}: {
  workspaceId: string
  canUpload: boolean
  batchId?: string
  fileId?: string
}) {
  const navigate = useNavigate()
  const [showUploadPanel, setShowUploadPanel] = useState(false)
  const [refreshToken, setRefreshToken] = useState(0)

  return (
    <PageShell
      title="Data Imports"
      description="Upload financial CSV and Excel files, track import batches, and inspect workspace ingestion history."
      actions={
        <div className="flex items-center gap-2">
          {!canUpload && (
            <Badge variant="neutral">Read-Only (Reviewer)</Badge>
          )}
          {canUpload && !batchId && (
            <Button
              type="button"
              variant="primary"
              size="sm"
              className="gap-1.5"
              onClick={() => setShowUploadPanel((prev) => !prev)}
            >
              <FileUp className="h-4 w-4" aria-hidden="true" />
              {showUploadPanel ? 'Close Upload' : 'New Import'}
            </Button>
          )}
        </div>
      }
    >
      {batchId && fileId ? (
        <ImportFileMappingWorkspace
          workspaceId={workspaceId}
          batchId={batchId}
          fileId={fileId}
          canEditMapping={canUpload}
          onBackToBatch={() => navigate(`/data-imports/${batchId}`)}
        />
      ) : batchId ? (
        <ImportBatchDetailView
          workspaceId={workspaceId}
          batchId={batchId}
          canEditMapping={canUpload}
          onBack={() => navigate('/data-imports')}
          onSelectBatch={(nextId) => navigate(`/data-imports/${nextId}`)}
          onConfigureFileMapping={(nextFileId) =>
            navigate(`/data-imports/${batchId}/files/${nextFileId}`)
          }
        />
      ) : (
        <div className="space-y-6">
          {canUpload && showUploadPanel && (
            <ImportUploadPanel
              onUploadSuccess={() => setRefreshToken((n) => n + 1)}
              onSelectBatch={(id) => navigate(`/data-imports/${id}`)}
            />
          )}
          <ImportBatchHistory
            workspaceId={workspaceId}
            refreshToken={refreshToken}
            onSelectBatch={(id) => navigate(`/data-imports/${id}`)}
          />
        </div>
      )}
    </PageShell>
  )
}

export function DataImportsPage() {
  const { batchId, fileId } = useParams<{ batchId?: string; fileId?: string }>()
  const navigate = useNavigate()
  const { activeMembership, activeWorkspaceId } = useAuth()
  const prevWorkspaceRef = useRef<string | null>(activeWorkspaceId)

  useEffect(() => {
    if (
      prevWorkspaceRef.current &&
      activeWorkspaceId &&
      prevWorkspaceRef.current !== activeWorkspaceId &&
      batchId
    ) {
      navigate('/data-imports', { replace: true })
    }
    prevWorkspaceRef.current = activeWorkspaceId
  }, [activeWorkspaceId, batchId, navigate])

  if (!activeWorkspaceId) {
    return null
  }

  const canUpload =
    activeMembership?.role === 'workspace_admin' ||
    activeMembership?.role === 'analyst'

  return (
    <WorkspaceDataImportsContent
      key={activeWorkspaceId}
      workspaceId={activeWorkspaceId}
      canUpload={canUpload}
      batchId={batchId}
      fileId={fileId}
    />
  )
}
