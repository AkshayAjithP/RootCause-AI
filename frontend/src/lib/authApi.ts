import { apiClient } from './apiClient'
import type {
  AuthMessageResponse,
  AuthTokenResponse,
  ChangePasswordRequest,
  CurrentUserProfileResponse,
  ForgotPasswordRequest,
  LoginRequest,
  ResetPasswordRequest,
} from '../types/auth'

const AUTH_CSRF_HEADER = {
  'X-Requested-With': 'RootCauseUI',
}

export async function login(
  payload: LoginRequest,
  signal?: AbortSignal,
): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>(
    '/api/v1/auth/login',
    payload,
    {
      credentials: 'include',
      skipAuth: true,
      skipWorkspace: true,
      signal,
    },
  )
  return response.data
}

export async function refreshSession(
  signal?: AbortSignal,
): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>(
    '/api/v1/auth/refresh',
    undefined,
    {
      credentials: 'include',
      headers: AUTH_CSRF_HEADER,
      skipAuth: true,
      skipWorkspace: true,
      signal,
    },
  )
  return response.data
}

export async function logoutSession(
  accessToken?: string | null,
): Promise<AuthMessageResponse> {
  const response = await apiClient.post<AuthMessageResponse>(
    '/api/v1/auth/logout',
    undefined,
    {
      credentials: 'include',
      headers: {
        ...AUTH_CSRF_HEADER,
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      skipAuth: true,
      skipWorkspace: true,
    },
  )
  return response.data
}

export async function logoutAllSessions(
  accessToken?: string | null,
): Promise<AuthMessageResponse> {
  const response = await apiClient.post<AuthMessageResponse>(
    '/api/v1/auth/logout-all',
    undefined,
    {
      credentials: 'include',
      headers: accessToken
        ? { Authorization: `Bearer ${accessToken}` }
        : undefined,
      skipAuth: true,
      skipWorkspace: true,
    },
  )
  return response.data
}

export async function changePassword(
  payload: ChangePasswordRequest,
  accessToken?: string | null,
): Promise<AuthMessageResponse> {
  const response = await apiClient.post<AuthMessageResponse>(
    '/api/v1/auth/change-password',
    payload,
    {
      credentials: 'include',
      headers: accessToken
        ? { Authorization: `Bearer ${accessToken}` }
        : undefined,
      skipWorkspace: true,
    },
  )
  return response.data
}

export async function getCurrentUserProfile(
  accessToken?: string | null,
  signal?: AbortSignal,
): Promise<CurrentUserProfileResponse> {
  const response = await apiClient.get<CurrentUserProfileResponse>(
    '/api/v1/auth/me',
    {
      headers: accessToken
        ? { Authorization: `Bearer ${accessToken}` }
        : undefined,
      skipWorkspace: true,
      signal,
    },
  )
  return response.data
}

export async function forgotPassword(
  payload: ForgotPasswordRequest,
): Promise<AuthMessageResponse> {
  const response = await apiClient.post<AuthMessageResponse>(
    '/api/v1/auth/forgot-password',
    payload,
    {
      skipAuth: true,
      skipWorkspace: true,
    },
  )
  return response.data
}

export async function resetPassword(
  payload: ResetPasswordRequest,
): Promise<AuthMessageResponse> {
  const response = await apiClient.post<AuthMessageResponse>(
    '/api/v1/auth/reset-password',
    payload,
    {
      credentials: 'include',
      skipAuth: true,
      skipWorkspace: true,
    },
  )
  return response.data
}
