import { apiClient } from './apiClient'
import type {
  AuditLogResponse,
  InvitationCreateRequest,
  PaginatedResponse,
  WorkspaceDetailResponse,
  WorkspaceInvitationResponse,
  WorkspaceMemberResponse,
} from '../types/admin'
import type { AuthMessageResponse, WorkspaceRole } from '../types/auth'

export async function updateWorkspaceName(
  workspaceId: string,
  name: string,
): Promise<WorkspaceDetailResponse> {
  const response = await apiClient.patch<WorkspaceDetailResponse>(
    `/api/v1/workspaces/${workspaceId}`,
    { name },
  )
  return response.data
}

export async function listWorkspaceMembers(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<WorkspaceMemberResponse[]> {
  const response = await apiClient.get<WorkspaceMemberResponse[]>(
    `/api/v1/workspaces/${workspaceId}/members`,
    { signal },
  )
  return response.data
}

export async function updateWorkspaceMemberRole(
  workspaceId: string,
  memberId: string,
  role: WorkspaceRole,
): Promise<WorkspaceMemberResponse> {
  const response = await apiClient.patch<WorkspaceMemberResponse>(
    `/api/v1/workspaces/${workspaceId}/members/${memberId}`,
    { role },
  )
  return response.data
}

export async function removeWorkspaceMember(
  workspaceId: string,
  memberId: string,
): Promise<AuthMessageResponse> {
  const response = await apiClient.delete<AuthMessageResponse>(
    `/api/v1/workspaces/${workspaceId}/members/${memberId}`,
  )
  return response.data
}

export async function listWorkspaceInvitations(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<WorkspaceInvitationResponse[]> {
  const response = await apiClient.get<WorkspaceInvitationResponse[]>(
    `/api/v1/workspaces/${workspaceId}/invitations`,
    { signal },
  )
  return response.data
}

export async function createWorkspaceInvitation(
  workspaceId: string,
  payload: InvitationCreateRequest,
): Promise<WorkspaceInvitationResponse> {
  const response = await apiClient.post<WorkspaceInvitationResponse>(
    `/api/v1/workspaces/${workspaceId}/invitations`,
    payload,
  )
  return response.data
}

export async function resendWorkspaceInvitation(
  workspaceId: string,
  invitationId: string,
): Promise<WorkspaceInvitationResponse> {
  const response = await apiClient.post<WorkspaceInvitationResponse>(
    `/api/v1/workspaces/${workspaceId}/invitations/${invitationId}/resend`,
  )
  return response.data
}

export async function revokeWorkspaceInvitation(
  workspaceId: string,
  invitationId: string,
): Promise<AuthMessageResponse> {
  const response = await apiClient.delete<AuthMessageResponse>(
    `/api/v1/workspaces/${workspaceId}/invitations/${invitationId}`,
  )
  return response.data
}

export async function listWorkspaceAuditLogs(
  workspaceId: string,
  params: {
    event_type?: string
    actor_user_id?: string
    limit?: number
    offset?: number
    signal?: AbortSignal
  } = {},
): Promise<PaginatedResponse<AuditLogResponse>> {
  const searchParams = new URLSearchParams()
  if (params.event_type?.trim()) {
    searchParams.set('event_type', params.event_type.trim())
  }
  if (params.actor_user_id?.trim()) {
    searchParams.set('actor_user_id', params.actor_user_id.trim())
  }
  searchParams.set('limit', String(params.limit ?? 20))
  searchParams.set('offset', String(params.offset ?? 0))

  const response = await apiClient.get<PaginatedResponse<AuditLogResponse>>(
    `/api/v1/workspaces/${workspaceId}/audit-logs?${searchParams.toString()}`,
    { signal: params.signal },
  )
  return response.data
}
