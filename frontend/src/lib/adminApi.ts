import { apiClient } from './apiClient'
import type {
  AdminUserCreateRequest,
  AdminUserCreatedResponse,
  AdminUserResponse,
  AdminWorkspaceCreateRequest,
  AdminWorkspaceResponse,
  AuditLogResponse,
  PaginatedResponse,
} from '../types/admin'

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const searchParams = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      searchParams.set(key, String(value))
    }
  }
  const query = searchParams.toString()
  return query ? `?${query}` : ''
}

export async function listAdminUsers(params: {
  is_active?: boolean | null
  search?: string
  limit?: number
  offset?: number
  signal?: AbortSignal
} = {}): Promise<PaginatedResponse<AdminUserResponse>> {
  const query = buildQuery({
    is_active: params.is_active ?? undefined,
    search: params.search?.trim(),
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  })
  const response = await apiClient.get<PaginatedResponse<AdminUserResponse>>(
    `/api/v1/admin/users${query}`,
    { skipWorkspace: true, signal: params.signal },
  )
  return response.data
}

export async function createAdminUser(
  payload: AdminUserCreateRequest,
): Promise<AdminUserCreatedResponse> {
  const response = await apiClient.post<AdminUserCreatedResponse>(
    '/api/v1/admin/users',
    payload,
    { skipWorkspace: true },
  )
  return response.data
}

export async function updateAdminUserStatus(
  userId: string,
  isActive: boolean,
): Promise<AdminUserResponse> {
  const response = await apiClient.patch<AdminUserResponse>(
    `/api/v1/admin/users/${userId}/status`,
    { is_active: isActive },
    { skipWorkspace: true },
  )
  return response.data
}

export async function listAdminWorkspaces(params: {
  is_active?: boolean | null
  limit?: number
  offset?: number
  signal?: AbortSignal
} = {}): Promise<PaginatedResponse<AdminWorkspaceResponse>> {
  const query = buildQuery({
    is_active: params.is_active ?? undefined,
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  })
  const response = await apiClient.get<PaginatedResponse<AdminWorkspaceResponse>>(
    `/api/v1/admin/workspaces${query}`,
    { skipWorkspace: true, signal: params.signal },
  )
  return response.data
}

export async function createAdminWorkspace(
  payload: AdminWorkspaceCreateRequest,
): Promise<AdminWorkspaceResponse> {
  const response = await apiClient.post<AdminWorkspaceResponse>(
    '/api/v1/admin/workspaces',
    payload,
    { skipWorkspace: true },
  )
  return response.data
}

export async function updateAdminWorkspaceStatus(
  workspaceId: string,
  isActive: boolean,
): Promise<AdminWorkspaceResponse> {
  const response = await apiClient.patch<AdminWorkspaceResponse>(
    `/api/v1/admin/workspaces/${workspaceId}/status`,
    { is_active: isActive },
    { skipWorkspace: true },
  )
  return response.data
}

export async function listPlatformAuditLogs(params: {
  event_type?: string
  actor_user_id?: string
  limit?: number
  offset?: number
  signal?: AbortSignal
} = {}): Promise<PaginatedResponse<AuditLogResponse>> {
  const query = buildQuery({
    event_type: params.event_type?.trim(),
    actor_user_id: params.actor_user_id?.trim(),
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  })
  const response = await apiClient.get<PaginatedResponse<AuditLogResponse>>(
    `/api/v1/admin/audit-logs${query}`,
    { skipWorkspace: true, signal: params.signal },
  )
  return response.data
}
