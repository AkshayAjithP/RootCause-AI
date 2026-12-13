import type { WorkspaceRole } from './auth'

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface AdminUserResponse {
  id: string
  username: string
  email: string
  full_name: string
  is_active: boolean
  is_super_admin: boolean
  must_change_password: boolean
  last_login_at: string | null
  created_at: string
  updated_at: string
}

export interface AdminUserCreateRequest {
  username: string
  email: string
  full_name: string
  initial_password?: string | null
  is_super_admin: boolean
  workspace_id?: string | null
  workspace_role?: WorkspaceRole | null
}

export interface AdminUserCreatedResponse {
  user: AdminUserResponse
  temporary_password: string | null
}

export interface AdminWorkspaceResponse {
  id: string
  name: string
  slug: string
  is_active: boolean
  deactivated_at: string | null
  active_member_count: number
  created_at: string
  updated_at: string
}

export interface AdminWorkspaceCreateRequest {
  name: string
  slug?: string | null
}

export interface AuditLogResponse {
  id: string
  actor_user_id: string | null
  event_type: string
  target_type: string | null
  target_id: string | null
  metadata_json: Record<string, unknown> | null
  correlation_id: string | null
  ip_address: string | null
  created_at: string
}

export interface WorkspaceDetailResponse {
  id: string
  name: string
  slug: string
  is_active: boolean
  role: WorkspaceRole
  created_at: string
  updated_at: string
}

export interface WorkspaceMemberResponse {
  id: string
  user_id: string
  username: string
  email: string
  full_name: string
  role: WorkspaceRole
  is_active: boolean
  created_at: string
}

export type InvitationStatus = 'pending' | 'accepted' | 'revoked' | 'expired'

export interface WorkspaceInvitationResponse {
  id: string
  workspace_id: string
  invited_email: string
  role: WorkspaceRole
  status: InvitationStatus
  expires_at: string
  accepted_at: string | null
  revoked_at: string | null
  created_at: string
}

export interface InvitationCreateRequest {
  email: string
  role: WorkspaceRole
}
