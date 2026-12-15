export type WorkspaceRole = 'workspace_admin' | 'analyst' | 'reviewer'

export type AuthStatus =
  | 'initializing'
  | 'authenticated'
  | 'unauthenticated'
  | 'unavailable'

export interface AuthenticatedUserSummary {
  id: string
  username: string
  email: string
  full_name: string
  is_super_admin: boolean
}

export interface AuthTokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  must_change_password: boolean
  user: AuthenticatedUserSummary
}

export interface MembershipSummary {
  workspace_id: string
  workspace_name: string
  workspace_slug: string
  role: WorkspaceRole
}

export interface CurrentUserProfileResponse {
  user: AuthenticatedUserSummary
  must_change_password: boolean
  memberships: MembershipSummary[]
}

export interface AuthMessageResponse {
  message: string
}

export interface LoginRequest {
  identifier: string
  password: string
}

export interface ChangePasswordRequest {
  current_password: string
  new_password: string
}

export interface ForgotPasswordRequest {
  email: string
}

export interface ResetPasswordRequest {
  token: string
  new_password: string
}

export interface WorkspaceSummary {
  workspace_id: string
  name: string
  slug: string
  is_active: boolean
  role: WorkspaceRole
  created_at: string
}
