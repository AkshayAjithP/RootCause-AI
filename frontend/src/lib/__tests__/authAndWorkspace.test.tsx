import { StrictMode } from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  AuthProvider,
  resetAuthSingleFlightForTests,
} from '../../app/AuthContext'
import { AppRouter } from '../../app/router'
import { ThemeProvider } from '../../app/ThemeContext'
import { getSafeRedirectPath } from '../../components/auth/ProtectedRoute'
import { ApiClientError, apiClient } from '../apiClient'
import type {
  AuthTokenResponse,
  CurrentUserProfileResponse,
} from '../../types/auth'

function jsonResponse(
  body: unknown,
  status = 200,
  headers: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      ...headers,
    },
  })
}

function renderWithRouter(initialEntries: string[] = ['/overview'], strict = false) {
  const tree = (
    <ThemeProvider>
      <MemoryRouter initialEntries={initialEntries}>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </MemoryRouter>
    </ThemeProvider>
  )

  return render(strict ? <StrictMode>{tree}</StrictMode> : tree)
}

const analystTokenResponse: AuthTokenResponse = {
  access_token: 'access-token-1',
  token_type: 'bearer',
  expires_in: 900,
  must_change_password: false,
  user: {
    id: 'user-1',
    username: 'analyst1',
    email: 'analyst1@example.com',
    full_name: 'Maya Lin',
    is_super_admin: false,
  },
}

const analystProfile: CurrentUserProfileResponse = {
  user: analystTokenResponse.user,
  must_change_password: false,
  memberships: [
    {
      workspace_id: 'ws-1',
      workspace_name: 'Acme Finance',
      workspace_slug: 'acme-finance',
      role: 'analyst',
    },
    {
      workspace_id: 'ws-2',
      workspace_name: 'Beta Audit',
      workspace_slug: 'beta-audit',
      role: 'workspace_admin',
    },
  ],
}

describe('WP-06.5 Auth, Protected Routes & Workspace Switcher', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetAuthSingleFlightForTests()
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('prevents open redirects in getSafeRedirectPath', () => {
    expect(getSafeRedirectPath('/exceptions?severity=high')).toBe(
      '/exceptions?severity=high',
    )
    expect(getSafeRedirectPath('//evil.com')).toBe('/overview')
    expect(getSafeRedirectPath('https://evil.com/phish')).toBe('/overview')
    expect(getSafeRedirectPath('/\\evil.com')).toBe('/overview')
    expect(getSafeRedirectPath('/login')).toBe('/overview')
    expect(getSafeRedirectPath(null)).toBe('/overview')
  })

  it('deduplicates refresh under React StrictMode double-mount and injects Bearer + X-Workspace-ID', async () => {
    let refreshCount = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCount += 1
        expect(init?.credentials).toBe('include')
        expect((init?.headers as Record<string, string>)['X-Requested-With']).toBe(
          'RootCauseUI',
        )
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/workspaces/probe')) {
        const headers = init?.headers as Record<string, string>
        return jsonResponse({
          auth: headers.Authorization,
          workspaceId: headers['X-Workspace-ID'],
        })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'], true)

    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
    expect(refreshCount).toBe(1)

    const probe = await apiClient.get<{ auth: string; workspaceId: string }>(
      '/api/v1/workspaces/probe',
    )
    expect(probe.data.auth).toBe('Bearer access-token-1')
    expect(probe.data.workspaceId).toBe('ws-1')
  })

  it('shows retryable unavailable state on network error during boot and recovers on retry', async () => {
    let failRefresh = true
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        if (failRefresh) {
          throw new TypeError('Failed to fetch')
        }
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])

    expect(
      await screen.findByText('Service temporarily unavailable'),
    ).toBeInTheDocument()
    expect(screen.queryByText('Sign in to RootCause AI')).not.toBeInTheDocument()

    failRefresh = false
    fireEvent.click(screen.getByRole('button', { name: /Retry session check/i }))

    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
  })

  it('single-flights concurrent 401 refreshes and clears auth state when refresh returns 401', async () => {
    let currentToken = 'expired-token'
    let refreshCalls = 0
    let failRefreshWith401 = false

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCalls += 1
        if (failRefreshWith401) {
          return jsonResponse(
            {
              error: {
                code: 'INVALID_TOKEN',
                message: 'Session expired',
                correlation_id: 'corr-1',
              },
            },
            401,
          )
        }
        currentToken = refreshCalls === 1 ? 'expired-token' : 'fresh-token-2'
        return jsonResponse({
          ...analystTokenResponse,
          access_token: currentToken,
        })
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/protected-a') || url.endsWith('/api/v1/protected-b')) {
        const authHeader = (init?.headers as Record<string, string>).Authorization
        if (failRefreshWith401 || authHeader !== 'Bearer fresh-token-2') {
          return jsonResponse(
            {
              error: {
                code: 'TOKEN_EXPIRED',
                message: 'Expired',
                correlation_id: 'corr-2',
              },
            },
            401,
          )
        }
        return jsonResponse({ ok: true })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
    expect(refreshCalls).toBe(1)

    // Both concurrent calls hit 401 and must share ONE refresh call.
    const [resA, resB] = await Promise.all([
      apiClient.get<{ ok: boolean }>('/api/v1/protected-a'),
      apiClient.get<{ ok: boolean }>('/api/v1/protected-b'),
    ])
    expect(resA.data.ok).toBe(true)
    expect(resB.data.ok).toBe(true)
    expect(refreshCalls).toBe(2)

    // Subsequent 401 when refresh itself fails with 401 clears auth and redirects to /login.
    failRefreshWith401 = true
    await expect(
      apiClient.get('/api/v1/protected-a'),
    ).rejects.toThrow('Expired')

    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()
  })

  it('enforces must_change_password and redirects to /login after password update', async () => {
    let loggedIn = false
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        if (!loggedIn) {
          return jsonResponse(
            { error: { code: 'NO_SESSION', message: 'Unauthorized', correlation_id: 'c1' } },
            401,
          )
        }
        return jsonResponse({
          ...analystTokenResponse,
          must_change_password: true,
        })
      }
      if (url.endsWith('/api/v1/auth/login')) {
        loggedIn = true
        return jsonResponse({
          ...analystTokenResponse,
          must_change_password: true,
        })
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          ...analystProfile,
          must_change_password: true,
        })
      }
      if (url.endsWith('/api/v1/auth/change-password')) {
        expect((init?.headers as Record<string, string>).Authorization).toBe(
          'Bearer access-token-1',
        )
        return jsonResponse({ message: 'Password updated successfully.' })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])

    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Username or email/i), {
      target: { value: 'analyst1' },
    })
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: 'InitialPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))

    expect(
      await screen.findByText('Password update required'),
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/^Current password$/i), {
      target: { value: 'InitialPass123!' },
    })
    fireEvent.change(screen.getByLabelText(/^New password$/i), {
      target: { value: 'NewStrongPass123!' },
    })
    fireEvent.change(screen.getByLabelText(/^Confirm new password$/i), {
      target: { value: 'NewStrongPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Update password/i }))

    expect(
      await screen.findAllByText('Password updated successfully.'),
    ).toHaveLength(1)
    expect(screen.getByText('Sign in to RootCause AI')).toBeInTheDocument()
  })

  it('switches active workspace and updates X-Workspace-ID and Administration visibility', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/workspaces/check')) {
        return jsonResponse({
          workspaceId: (init?.headers as Record<string, string>)['X-Workspace-ID'],
        })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])

    expect(await screen.findByText('Acme Finance')).toBeInTheDocument()
    // ws-1 has role 'analyst' -> Administration should be hidden.
    expect(screen.queryByRole('link', { name: 'Administration' })).not.toBeInTheDocument()

    // Switch to ws-2 ('Beta Audit' where role is 'workspace_admin').
    fireEvent.click(screen.getByRole('button', { name: /Active workspace/i }))
    fireEvent.click(screen.getByRole('option', { name: /Beta Audit/i }))

    expect(await screen.findByText('Beta Audit')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Administration' })).toBeInTheDocument()

    const check = await apiClient.get<{ workspaceId: string }>(
      '/api/v1/workspaces/check',
    )
    expect(check.data.workspaceId).toBe('ws-2')
  })

  it('keeps Super Admin without workspace membership isolated from workspace pages', async () => {
    const superAdminToken: AuthTokenResponse = {
      access_token: 'sa-token',
      token_type: 'bearer',
      expires_in: 900,
      must_change_password: false,
      user: {
        id: 'sa-1',
        username: 'superadmin',
        email: 'sa@example.com',
        full_name: 'Platform Admin',
        is_super_admin: true,
      },
    }

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(superAdminToken)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          user: superAdminToken.user,
          must_change_password: false,
          memberships: [],
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/'])

    // Super Admin with 0 memberships lands on /administration and does not see Overview link.
    expect(
      await screen.findByRole('heading', { name: 'Administration' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Overview' })).not.toBeInTheDocument()
    expect(screen.getByTestId('workspace-status-empty')).toHaveTextContent(
      'Platform Admin',
    )
  })

  it('supports forgot-password, reset-password, and logout actions', async () => {
    let allowRefresh = false
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/forgot-password')) {
        return jsonResponse({
          message: 'If an active account exists, reset instructions were sent.',
        })
      }
      if (url.endsWith('/api/v1/auth/reset-password')) {
        return jsonResponse({
          message: 'Your password has been reset.',
        })
      }
      if (url.endsWith('/api/v1/auth/refresh')) {
        if (!allowRefresh) {
          return jsonResponse(
            { error: { code: 'NO_SESSION', message: 'Unauthorized', correlation_id: 'c1' } },
            401,
          )
        }
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/auth/logout')) {
        expect((init?.headers as Record<string, string>)['X-Requested-With']).toBe(
          'RootCauseUI',
        )
        return jsonResponse({ message: 'Signed out.' })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    const { unmount } = renderWithRouter(['/forgot-password'])

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: 'analyst1@example.com' },
    })
    fireEvent.click(
      screen.getByRole('button', { name: /Send reset instructions/i }),
    )
    expect(
      await screen.findByText(/If an active account exists/i),
    ).toBeInTheDocument()
    unmount()

    const resetView = renderWithRouter(['/reset-password?token=reset-tok-1'])
    fireEvent.change(screen.getByLabelText(/^New password$/i), {
      target: { value: 'NewResetPass123!' },
    })
    fireEvent.change(screen.getByLabelText(/^Confirm new password$/i), {
      target: { value: 'NewResetPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Reset password/i }))
    expect(
      await screen.findByText(/Your password has been reset/i),
    ).toBeInTheDocument()
    resetView.unmount()

    allowRefresh = true
    resetAuthSingleFlightForTests()
    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Sign Out$/i }))
    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()
  })

  it('calls logout-all without triggering an extra refresh on 401 and clears auth state', async () => {
    let refreshCount = 0
    let logoutAllCalls = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCount += 1
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/auth/logout-all')) {
        logoutAllCalls += 1
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-la' } },
          401,
        )
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
    expect(refreshCount).toBe(1)

    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /Sign Out All Devices/i }))

    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()
    expect(logoutAllCalls).toBe(1)
    expect(refreshCount).toBe(1)
  })

  it('still clears local auth state and redirects to /login when backend logout fails', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/auth/logout')) {
        return jsonResponse({ error: { code: 'SERVER_ERROR', message: 'Fail', correlation_id: 'c-lo' } }, 500)
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Sign Out$/i }))

    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()
  })

  it('prevents stale in-flight refresh from overwriting a newer login', async () => {
    let resolveStaleRefresh!: (value: Response) => void
    const staleRefreshPromise = new Promise<Response>((resolve) => {
      resolveStaleRefresh = resolve
    })

    const newerUserToken: AuthTokenResponse = {
      ...analystTokenResponse,
      access_token: 'newer-login-token',
      user: {
        ...analystTokenResponse.user,
        id: 'user-2',
        username: 'reviewer1',
        full_name: 'Elena Vance',
      },
    }

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return staleRefreshPromise
      }
      if (url.endsWith('/api/v1/auth/login')) {
        return jsonResponse(newerUserToken)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          user: newerUserToken.user,
          must_change_password: false,
          memberships: [analystProfile.memberships[0]],
        })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    // Boot starts in initializing while refresh is pending, then user logs in after boot fails or directly.
    // Trigger 401 refresh via apiClient while already logged in, then logout before refresh resolves.
    resetAuthSingleFlightForTests()
    let refreshCall = 0
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCall += 1
        if (refreshCall === 1) {
          return jsonResponse(analystTokenResponse)
        }
        return staleRefreshPromise
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/protected-stale')) {
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-s' } },
          401,
        )
      }
      if (url.endsWith('/api/v1/auth/logout')) {
        return jsonResponse({ message: 'Signed out.' })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()

    // Start a 401-triggered refresh in the background, then immediately sign out.
    const pendingProtected = apiClient.get('/api/v1/protected-stale').catch(() => null)
    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Sign Out$/i }))

    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()

    // Now resolve the stale refresh; auth state must remain unauthenticated.
    resolveStaleRefresh(jsonResponse(newerUserToken))
    await pendingProtected

    expect(screen.getByText('Sign in to RootCause AI')).toBeInTheDocument()
    expect(screen.queryByText('Elena Vance')).not.toBeInTheDocument()
  })

  it('clears stale localStorage workspace ID when removed or when memberships are empty', async () => {
    window.localStorage.setItem('rootcause_active_workspace_id', 'ws-removed-999')
    let emptyMemberships = false

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          ...analystProfile,
          memberships: emptyMemberships ? [] : analystProfile.memberships,
        })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    const view1 = renderWithRouter(['/overview'])
    expect(await screen.findByText('Acme Finance')).toBeInTheDocument()
    expect(window.localStorage.getItem('rootcause_active_workspace_id')).toBe(
      'ws-1',
    )
    view1.unmount()

    emptyMemberships = true
    resetAuthSingleFlightForTests()
    renderWithRouter(['/overview'])
    expect(
      await screen.findByText('Workspace membership required'),
    ).toBeInTheDocument()
    expect(
      window.localStorage.getItem('rootcause_active_workspace_id'),
    ).toBeNull()
  })

  it('blocks Super Admin without membership from direct /overview navigation and blocks Analyst/Reviewer from /administration', async () => {
    let mode: 'super_admin' | 'analyst' | 'reviewer' = 'super_admin'

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse({
          ...analystTokenResponse,
          user: {
            ...analystTokenResponse.user,
            full_name: mode === 'super_admin' ? 'Platform Admin' : 'Maya Lin',
            is_super_admin: mode === 'super_admin',
          },
        })
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          user: {
            ...analystTokenResponse.user,
            full_name: mode === 'super_admin' ? 'Platform Admin' : 'Maya Lin',
            is_super_admin: mode === 'super_admin',
          },
          must_change_password: false,
          memberships:
            mode === 'super_admin'
              ? []
              : [
                  {
                    ...analystProfile.memberships[0],
                    role: mode,
                  },
                ],
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    const saView = renderWithRouter(['/overview'])
    expect(
      await screen.findByText('Workspace membership required'),
    ).toBeInTheDocument()
    saView.unmount()

    mode = 'analyst'
    resetAuthSingleFlightForTests()
    const analystView = renderWithRouter(['/administration'])
    expect(
      await screen.findByText('Administration access required'),
    ).toBeInTheDocument()
    analystView.unmount()

    mode = 'reviewer'
    resetAuthSingleFlightForTests()
    renderWithRouter(['/administration'])
    expect(
      await screen.findByText('Administration access required'),
    ).toBeInTheDocument()
  })

  it('displays backend error on invalid password reset token and supports password visibility toggle', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(
          { error: { code: 'NO_SESSION', message: 'Unauthorized', correlation_id: 'c1' } },
          401,
        )
      }
      if (url.endsWith('/api/v1/auth/reset-password')) {
        return jsonResponse(
          {
            error: {
              code: 'INVALID_RESET_TOKEN',
              message: 'Password reset token is invalid or has expired.',
              correlation_id: 'c-rst',
            },
          },
          400,
        )
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    const resetView = renderWithRouter(['/reset-password?token=bad-token'])

    const newPwdInput = screen.getByLabelText(/^New password$/i) as HTMLInputElement
    expect(newPwdInput.type).toBe('password')
    const toggleBtn = screen.getByRole('button', { name: /Show new password/i })
    fireEvent.click(toggleBtn)
    expect(newPwdInput.type).toBe('text')
    expect(toggleBtn).toHaveAttribute('aria-pressed', 'true')

    fireEvent.change(newPwdInput, { target: { value: 'NewResetPass123!' } })
    fireEvent.change(screen.getByLabelText(/^Confirm new password$/i), {
      target: { value: 'NewResetPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Reset password/i }))

    expect(
      await screen.findByText('Password reset token is invalid or has expired.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Set a new password')).toBeInTheDocument()
    resetView.unmount()
  })

  it('prevents User A in-flight refresh from overwriting User B newer login state', async () => {
    let resolveUserARefresh!: (value: Response) => void
    const userAPendingRefresh = new Promise<Response>((resolve) => {
      resolveUserARefresh = resolve
    })

    const userAStaleRefreshToken: AuthTokenResponse = {
      ...analystTokenResponse,
      access_token: 'token-user-a-stale',
    }

    const userBToken: AuthTokenResponse = {
      access_token: 'token-user-b',
      token_type: 'bearer',
      expires_in: 900,
      must_change_password: false,
      user: {
        id: 'user-b',
        username: 'claire_b',
        email: 'claire_b@example.com',
        full_name: 'Claire Bennett',
        is_super_admin: false,
      },
    }

    const userBProfile: CurrentUserProfileResponse = {
      user: userBToken.user,
      must_change_password: false,
      memberships: [
        {
          workspace_id: 'ws-user-b',
          workspace_name: 'Gamma Controls',
          workspace_slug: 'gamma-controls',
          role: 'workspace_admin',
        },
      ],
    }

    let refreshCall = 0
    let activeUser: 'A' | 'B' = 'A'

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCall += 1
        if (refreshCall === 1) {
          return jsonResponse(analystTokenResponse)
        }
        return userAPendingRefresh
      }
      if (url.endsWith('/api/v1/auth/login')) {
        activeUser = 'B'
        return jsonResponse(userBToken)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(activeUser === 'B' ? userBProfile : analystProfile)
      }
      if (url.endsWith('/api/v1/auth/logout')) {
        return jsonResponse({ message: 'Signed out.' })
      }
      if (url.endsWith('/api/v1/protected-stale-login')) {
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-ab' } },
          401,
        )
      }
      if (url.endsWith('/api/v1/workspaces/probe-b')) {
        const headers = init?.headers as Record<string, string>
        return jsonResponse({
          auth: headers.Authorization,
          workspaceId: headers['X-Workspace-ID'],
        })
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()
    expect(screen.getByText('Acme Finance')).toBeInTheDocument()

    // Trigger 401 for User A so its refresh request stays pending.
    const pendingUserARequest = apiClient
      .get('/api/v1/protected-stale-login')
      .catch(() => null)

    // Log out User A and log in as User B while User A's refresh is still pending.
    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Sign Out$/i }))
    expect(
      await screen.findByText('Sign in to RootCause AI'),
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Username or email/i), {
      target: { value: 'claire_b' },
    })
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: 'UserBPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))

    expect(await screen.findByText('Claire Bennett')).toBeInTheDocument()
    expect(screen.getByText('Gamma Controls')).toBeInTheDocument()

    // Now resolve User A's stale refresh; User B's state must remain untouched.
    resolveUserARefresh(jsonResponse(userAStaleRefreshToken))
    await pendingUserARequest

    expect(screen.getByText('Claire Bennett')).toBeInTheDocument()
    expect(screen.getByText('Gamma Controls')).toBeInTheDocument()
    expect(screen.queryByText('Maya Lin')).not.toBeInTheDocument()
    expect(screen.queryByText('Acme Finance')).not.toBeInTheDocument()

    const probe = await apiClient.get<{ auth: string; workspaceId: string }>(
      '/api/v1/workspaces/probe-b',
    )
    expect(probe.data.auth).toBe('Bearer token-user-b')
    expect(probe.data.workspaceId).toBe('ws-user-b')
  })

  it('aborts an in-flight refresh before dispatching login so stale refresh cookies cannot overwrite login', async () => {
    let refreshSignal: AbortSignal | undefined
    const eventLog: string[] = []
    let resolvePendingRefresh!: (value: Response) => void
    const pendingRefresh = new Promise<Response>((resolve) => {
      resolvePendingRefresh = resolve
    })

    let refreshCount = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCount += 1
        if (refreshCount === 1) {
          return jsonResponse(analystTokenResponse)
        }
        refreshSignal = init?.signal ?? undefined
        eventLog.push('refresh-started')
        return pendingRefresh
      }
      if (url.endsWith('/api/v1/auth/login')) {
        eventLog.push(
          refreshSignal?.aborted
            ? 'login-after-refresh-aborted'
            : 'login-with-active-refresh',
        )
        return jsonResponse({
          access_token: 'access-token-elena',
          token_type: 'bearer',
          expires_in: 900,
          must_change_password: false,
          user: {
            id: 'user-elena',
            username: 'admin',
            email: 'elena@example.com',
            full_name: 'Elena Vance',
            is_super_admin: true,
          },
        })
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          user: {
            id: 'user-elena',
            username: 'admin',
            email: 'elena@example.com',
            full_name: 'Elena Vance',
            is_super_admin: true,
          },
          must_change_password: false,
          memberships: [],
        })
      }
      if (url.endsWith('/api/v1/auth/logout')) {
        return jsonResponse({ message: 'Signed out.' })
      }
      if (url.endsWith('/api/v1/protected-cookie-race')) {
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-cookie' } },
          401,
        )
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()

    const pendingReq = apiClient.get('/api/v1/protected-cookie-race').catch(() => null)
    await waitFor(() => expect(refreshSignal).toBeDefined())

    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Sign Out$/i }))
    expect(await screen.findByText('Sign in to RootCause AI')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Username or email/i), {
      target: { value: 'admin' },
    })
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: 'AdminPass123!' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))

    expect(await screen.findByText('Elena Vance')).toBeInTheDocument()
    expect(eventLog).toEqual(['refresh-started', 'login-after-refresh-aborted'])

    resolvePendingRefresh(jsonResponse(analystTokenResponse))
    await pendingReq
  })

  it('aborts 401 retry with WORKSPACE_CHANGED if active workspace changes during refresh', async () => {
    let resolveRefresh!: (value: Response) => void
    const heldRefresh = new Promise<Response>((resolve) => {
      resolveRefresh = resolve
    })

    let refreshCount = 0
    let protectedCalls = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCount += 1
        if (refreshCount === 1) {
          return jsonResponse(analystTokenResponse)
        }
        return heldRefresh
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/workspaces/resource')) {
        protectedCalls += 1
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-ws' } },
          401,
        )
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Acme Finance')).toBeInTheDocument()

    const requestPromise = apiClient
      .get('/api/v1/workspaces/resource')
      .catch((err: unknown) => err)

    await waitFor(() => expect(refreshCount).toBe(2))

    fireEvent.click(screen.getByRole('button', { name: /Active workspace/i }))
    fireEvent.click(screen.getByRole('option', { name: /Beta Audit/i }))
    expect(screen.getByText('Beta Audit')).toBeInTheDocument()

    resolveRefresh(jsonResponse(analystTokenResponse))
    const result = await requestPromise

    expect(result).toBeInstanceOf(ApiClientError)
    expect((result as ApiClientError).code).toBe('WORKSPACE_CHANGED')
    expect(protectedCalls).toBe(1)
  })

  it('clears local auth state and redirects to /login when logoutAll fails on backend', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(analystTokenResponse)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/auth/logout-all')) {
        return jsonResponse(
          { error: { code: 'INTERNAL_ERROR', message: 'Server error', correlation_id: 'c-la' } },
          500,
        )
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /User account menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /Sign Out All Devices/i }))

    expect(await screen.findByText('Sign in to RootCause AI')).toBeInTheDocument()
  })

  it('propagates transient 503 during 401 refresh without infinite retry or clearing auth state', async () => {
    let refreshCalls = 0
    let protectedCalls = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        refreshCalls += 1
        if (refreshCalls === 1) {
          return jsonResponse(analystTokenResponse)
        }
        return jsonResponse(
          { error: { code: 'SERVICE_UNAVAILABLE', message: 'Upstream busy', correlation_id: 'c-503' } },
          503,
        )
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse(analystProfile)
      }
      if (url.endsWith('/api/v1/workspaces/transient-test')) {
        protectedCalls += 1
        return jsonResponse(
          { error: { code: 'TOKEN_EXPIRED', message: 'Expired', correlation_id: 'c-401' } },
          401,
        )
      }
      return jsonResponse({ status: 'ok', service: 'RootCause AI', version: '0.1.0', environment: 'test' })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderWithRouter(['/overview'])
    expect(await screen.findByText('Maya Lin')).toBeInTheDocument()

    const err = await apiClient
      .get('/api/v1/workspaces/transient-test')
      .catch((e: unknown) => e)

    expect(err).toBeInstanceOf(ApiClientError)
    expect((err as ApiClientError).status).toBe(503)
    expect(refreshCalls).toBe(2)
    expect(protectedCalls).toBe(1)
    expect(screen.getByText('Maya Lin')).toBeInTheDocument()
  })
})
