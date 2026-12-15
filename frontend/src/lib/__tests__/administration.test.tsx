import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  AuthProvider,
  resetAuthSingleFlightForTests,
} from '../../app/AuthContext'
import { AppRouter } from '../../app/router'
import { ThemeProvider } from '../../app/ThemeContext'
import type { AuthTokenResponse, CurrentUserProfileResponse } from '../../types/auth'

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

function renderApp(initialEntries: string[] = ['/administration']) {
  return render(
    <ThemeProvider>
      <MemoryRouter initialEntries={initialEntries}>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </MemoryRouter>
    </ThemeProvider>,
  )
}

const superAdminUser = {
  id: 'sa-1',
  username: 'superadmin',
  email: 'sa@example.com',
  full_name: 'Platform Admin',
  is_super_admin: true,
}

const wsAdminUser = {
  id: 'wsa-1',
  username: 'wsa_admin',
  email: 'wsa@example.com',
  full_name: 'Jordan Reid',
  is_super_admin: false,
}

const superAdminToken: AuthTokenResponse = {
  access_token: 'sa-access-token',
  token_type: 'bearer',
  expires_in: 900,
  must_change_password: false,
  user: superAdminUser,
}

const wsAdminToken: AuthTokenResponse = {
  access_token: 'wsa-access-token',
  token_type: 'bearer',
  expires_in: 900,
  must_change_password: false,
  user: wsAdminUser,
}

describe('WP-06.6 Administration UI & Multi-Tenant Isolation', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.sessionStorage.clear()
    resetAuthSingleFlightForTests()
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders Platform Admin only for Super Admin without membership, sends no X-Workspace-ID, and manages temporary passwords securely', async () => {
    const adminRequests: Array<{ url: string; workspaceHeader?: string }> = []
    let usersList = [
      {
        id: 'sa-1',
        username: 'superadmin',
        email: 'sa@example.com',
        full_name: 'Platform Admin',
        is_active: true,
        is_super_admin: true,
        must_change_password: false,
        last_login_at: null,
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
      {
        id: 'u-2',
        username: 'analyst_one',
        email: 'analyst1@example.com',
        full_name: 'Analyst One',
        is_active: true,
        is_super_admin: false,
        must_change_password: true,
        last_login_at: null,
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
    ]
    let workspacesList = [
      {
        id: 'ws-1',
        name: 'Acme Finance',
        slug: 'acme-finance',
        is_active: true,
        deactivated_at: null,
        active_member_count: 3,
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
    ]

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = (init?.headers ?? {}) as Record<string, string>

      if (url.includes('/api/v1/admin/')) {
        adminRequests.push({ url, workspaceHeader: headers['X-Workspace-ID'] })
      }

      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(superAdminToken)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        const profile: CurrentUserProfileResponse = {
          user: superAdminUser,
          must_change_password: false,
          memberships: [],
        }
        return jsonResponse(profile)
      }
      if (url.includes('/api/v1/admin/users') && init?.method === 'POST') {
        const created = {
          id: 'u-3',
          username: 'new_analyst',
          email: 'new@example.com',
          full_name: 'New Analyst',
          is_active: true,
          is_super_admin: false,
          must_change_password: true,
          last_login_at: null,
          created_at: '2026-12-02T10:00:00Z',
          updated_at: '2026-12-02T10:00:00Z',
        }
        usersList = [created, ...usersList]
        return jsonResponse(
          { user: created, temporary_password: 'OneTimeTempPassword!99' },
          201,
        )
      }
      if (url.includes('/api/v1/admin/users/u-2/status') && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body)) as { is_active: boolean }
        usersList = usersList.map((u) =>
          u.id === 'u-2' ? { ...u, is_active: body.is_active } : u,
        )
        return jsonResponse(usersList.find((u) => u.id === 'u-2'))
      }
      if (url.includes('/api/v1/admin/users')) {
        return jsonResponse({
          items: usersList,
          total: usersList.length,
          limit: 10,
          offset: 0,
        })
      }
      if (url.includes('/api/v1/admin/workspaces') && init?.method === 'POST') {
        const created = {
          id: 'ws-2',
          name: 'Delta Treasury',
          slug: 'delta-treasury',
          is_active: true,
          deactivated_at: null,
          active_member_count: 0,
          created_at: '2026-12-02T10:00:00Z',
          updated_at: '2026-12-02T10:00:00Z',
        }
        workspacesList = [created, ...workspacesList]
        return jsonResponse(created, 201)
      }
      if (url.includes('/api/v1/admin/workspaces/ws-1/status') && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body)) as { is_active: boolean }
        workspacesList = workspacesList.map((w) =>
          w.id === 'ws-1' ? { ...w, is_active: body.is_active } : w,
        )
        return jsonResponse(workspacesList.find((w) => w.id === 'ws-1'))
      }
      if (url.includes('/api/v1/admin/workspaces')) {
        return jsonResponse({
          items: workspacesList,
          total: workspacesList.length,
          limit: 10,
          offset: 0,
        })
      }
      if (url.includes('/api/v1/admin/audit-logs')) {
        return jsonResponse({
          items: [
            {
              id: 'log-p1',
              actor_user_id: 'sa-1',
              event_type: 'admin.user_created',
              target_type: 'user',
              target_id: 'u-3',
              metadata_json: null,
              correlation_id: 'corr-plat-1',
              ip_address: '127.0.0.1',
              created_at: '2026-12-02T10:00:00Z',
            },
          ],
          total: 1,
          limit: 10,
          offset: 0,
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp(['/administration'])

    expect(await screen.findByRole('tab', { name: /Platform Users/i })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: /^Members$/i })).not.toBeInTheDocument()
    expect(await screen.findByText('Analyst One')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Current user/i })).toBeDisabled()

    // Create user and verify one-time temporary password is shown only in memory
    fireEvent.click(screen.getByRole('button', { name: /Create user/i }))
    fireEvent.change(screen.getByLabelText(/^Username$/i), {
      target: { value: 'new_analyst' },
    })
    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: 'new@example.com' },
    })
    fireEvent.change(screen.getByLabelText(/^Full name$/i), {
      target: { value: 'New Analyst' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Create user account/i }))

    expect(await screen.findByTestId('temporary-password-value')).toHaveTextContent(
      'OneTimeTempPassword!99',
    )
    expect(JSON.stringify(window.localStorage)).not.toContain(
      'OneTimeTempPassword!99',
    )
    expect(JSON.stringify(window.sessionStorage)).not.toContain(
      'OneTimeTempPassword!99',
    )

    fireEvent.click(
      screen.getByRole('button', { name: /Dismiss temporary password/i }),
    )
    expect(
      screen.queryByTestId('temporary-password-value'),
    ).not.toBeInTheDocument()

    // Deactivate user via ConfirmDialog (index 1 is Analyst One / u-2)
    fireEvent.click(screen.getAllByRole('button', { name: /^Deactivate$/i })[1])
    fireEvent.click(screen.getByRole('button', { name: /Deactivate user/i }))
    await waitFor(() => {
      expect(screen.getByText('Inactive')).toBeInTheDocument()
    })

    // Switch to Platform Workspaces tab -> create & suspend
    fireEvent.click(screen.getByRole('tab', { name: /Platform Workspaces/i }))
    expect(await screen.findByText('Acme Finance')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Create workspace/i }))
    fireEvent.change(screen.getByLabelText(/Workspace name/i), {
      target: { value: 'Delta Treasury' },
    })
    fireEvent.click(
      screen.getByRole('button', { name: /Create workspace/i }),
    )
    expect(await screen.findByText('Delta Treasury')).toBeInTheDocument()

    // Switch to Platform Audit Logs tab
    fireEvent.click(screen.getByRole('tab', { name: /Platform Audit Logs/i }))
    expect(await screen.findByText('admin.user_created')).toBeInTheDocument()
    expect(screen.getByText('corr-plat-1')).toBeInTheDocument()

    // Platform requests must never require or send X-Workspace-ID
    expect(adminRequests.length).toBeGreaterThan(0)
    for (const req of adminRequests) {
      expect(req.workspaceHeader).toBeUndefined()
    }
  })

  it('supports Workspace Admin members, last-admin conflict, invitations, settings, and workspace audit logs without platform tabs', async () => {
    let members = [
      {
        id: 'mem-1',
        user_id: 'wsa-1',
        username: 'wsa_admin',
        email: 'wsa@example.com',
        full_name: 'Jordan Reid',
        role: 'workspace_admin',
        is_active: true,
        created_at: '2026-12-01T10:00:00Z',
      },
      {
        id: 'mem-2',
        user_id: 'u-analyst',
        username: 'analyst_two',
        email: 'a2@example.com',
        full_name: 'Sam Patel',
        role: 'analyst',
        is_active: true,
        created_at: '2026-12-01T10:00:00Z',
      },
    ]
    let invitations = [
      {
        id: 'inv-1',
        workspace_id: 'ws-a',
        invited_email: 'pending@example.com',
        role: 'reviewer',
        status: 'pending',
        expires_at: '2026-12-20T10:00:00Z',
        accepted_at: null,
        revoked_at: null,
        created_at: '2026-12-01T10:00:00Z',
      },
    ]

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse(wsAdminToken)
      }
      if (url.endsWith('/api/v1/auth/me')) {
        const profile: CurrentUserProfileResponse = {
          user: wsAdminUser,
          must_change_password: false,
          memberships: [
            {
              workspace_id: 'ws-a',
              workspace_name: 'Acme Finance',
              workspace_slug: 'acme-finance',
              role: 'workspace_admin',
            },
          ],
        }
        return jsonResponse(profile)
      }
      if (
        url.endsWith('/api/v1/workspaces/ws-a/members') &&
        (!init?.method || init.method === 'GET')
      ) {
        return jsonResponse(members)
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/members/mem-1') && init?.method === 'PATCH') {
        return jsonResponse(
          {
            error: {
              code: 'LAST_WORKSPACE_ADMIN',
              message: 'Cannot demote the last active Workspace Admin.',
              correlation_id: 'corr-last-admin',
            },
          },
          409,
        )
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/members/mem-2') && init?.method === 'DELETE') {
        members = members.filter((m) => m.id !== 'mem-2')
        return jsonResponse({ message: 'Workspace member removed successfully.' })
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/invitations') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body)) as { email: string; role: string }
        const created = {
          id: 'inv-2',
          workspace_id: 'ws-a',
          invited_email: body.email,
          role: body.role,
          status: 'pending',
          expires_at: '2026-12-21T10:00:00Z',
          accepted_at: null,
          revoked_at: null,
          created_at: '2026-12-02T10:00:00Z',
        }
        invitations = [created, ...invitations]
        return jsonResponse(created, 201)
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/invitations/inv-1/resend')) {
        return jsonResponse(invitations[0])
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/invitations/inv-1') && init?.method === 'DELETE') {
        invitations = invitations.map((i) =>
          i.id === 'inv-1' ? { ...i, status: 'revoked' } : i,
        )
        return jsonResponse({ message: 'Invitation revoked successfully.' })
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/invitations')) {
        return jsonResponse(invitations)
      }
      if (url.endsWith('/api/v1/workspaces/ws-a') && init?.method === 'PATCH') {
        return jsonResponse({
          id: 'ws-a',
          name: 'Acme Renamed',
          slug: 'acme-finance',
          is_active: true,
          role: 'workspace_admin',
          created_at: '2026-12-01T10:00:00Z',
          updated_at: '2026-12-02T10:00:00Z',
        })
      }
      if (url.includes('/api/v1/workspaces/ws-a/audit-logs')) {
        return jsonResponse({
          items: [
            {
              id: 'wlog-1',
              actor_user_id: 'wsa-1',
              event_type: 'workspace.member_removed',
              target_type: 'workspace_membership',
              target_id: 'mem-2',
              metadata_json: null,
              correlation_id: 'corr-ws-1',
              ip_address: '127.0.0.1',
              created_at: '2026-12-02T10:00:00Z',
            },
          ],
          total: 1,
          limit: 10,
          offset: 0,
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp(['/administration'])

    expect(await screen.findByText('Sam Patel')).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: /Platform Users/i })).not.toBeInTheDocument()

    // Last-admin conflict displays cleanly
    fireEvent.change(screen.getByLabelText(/Role for Jordan Reid/i), {
      target: { value: 'analyst' },
    })
    expect(
      await screen.findByText('Cannot demote the last active Workspace Admin.'),
    ).toBeInTheDocument()

    // Remove Sam Patel with confirmation
    fireEvent.click(screen.getAllByRole('button', { name: /^Remove$/i })[1])
    fireEvent.click(screen.getByRole('button', { name: /Remove member/i }))
    await waitFor(() => {
      expect(screen.queryByText('Sam Patel')).not.toBeInTheDocument()
    })

    // Invitations tab -> create & revoke (and verify Super Admin is not an invitation role)
    fireEvent.click(screen.getByRole('tab', { name: /^Invitations$/i }))
    expect(await screen.findByText('pending@example.com')).toBeInTheDocument()
    const roleSelect = screen.getByLabelText(/Invitation role/i)
    expect(roleSelect).not.toHaveTextContent(/Super Admin/i)

    fireEvent.change(screen.getByLabelText(/Invitation email/i), {
      target: { value: 'invitee@example.com' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Send invite/i }))
    expect(await screen.findByText('invitee@example.com')).toBeInTheDocument()

    // Workspace Settings tab
    fireEvent.click(screen.getByRole('tab', { name: /Workspace Settings/i }))
    fireEvent.change(screen.getByLabelText(/Workspace name/i), {
      target: { value: 'Acme Renamed' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Save workspace name/i }))
    expect(
      await screen.findByText('Workspace renamed to "Acme Renamed".'),
    ).toBeInTheDocument()

    // Workspace Audit Logs tab
    fireEvent.click(screen.getByRole('tab', { name: /Workspace Audit Logs/i }))
    expect(
      await screen.findByText('workspace.member_removed'),
    ).toBeInTheDocument()
    expect(screen.getByText('corr-ws-1')).toBeInTheDocument()
  })

  it('prevents stale Workspace A responses from overwriting Workspace B after switching while pending, and exposes both scopes to Super Admin with membership', async () => {
    let resolveWsAMembers!: (value: Response) => void
    const wsAMembersPending = new Promise<Response>((resolve) => {
      resolveWsAMembers = resolve
    })

    const dualUser = {
      ...superAdminUser,
      full_name: 'Dual Admin',
    }

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/refresh')) {
        return jsonResponse({ ...superAdminToken, user: dualUser })
      }
      if (url.endsWith('/api/v1/auth/me')) {
        return jsonResponse({
          user: dualUser,
          must_change_password: false,
          memberships: [
            {
              workspace_id: 'ws-a',
              workspace_name: 'Workspace Alpha',
              workspace_slug: 'ws-alpha',
              role: 'workspace_admin',
            },
            {
              workspace_id: 'ws-b',
              workspace_name: 'Workspace Beta',
              workspace_slug: 'ws-beta',
              role: 'workspace_admin',
            },
          ],
        })
      }
      if (url.endsWith('/api/v1/workspaces/ws-a/members')) {
        return wsAMembersPending
      }
      if (url.endsWith('/api/v1/workspaces/ws-b/members')) {
        return jsonResponse([
          {
            id: 'mb-1',
            user_id: 'ub-1',
            username: 'beta_user',
            email: 'beta@example.com',
            full_name: 'Beta Member',
            role: 'reviewer',
            is_active: true,
            created_at: '2026-12-01T10:00:00Z',
          },
        ])
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp(['/administration'])

    // Super Admin with explicit workspace_admin membership sees both Workspace and Platform tabs
    expect(await screen.findByRole('tab', { name: /^Members$/i })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Platform Users/i })).toBeInTheDocument()

    // Workspace Alpha members request is still pending; switch immediately to Workspace Beta
    fireEvent.click(screen.getByRole('button', { name: /Active workspace/i }))
    fireEvent.click(screen.getByRole('option', { name: /Workspace Beta/i }))

    expect(await screen.findByText('Beta Member')).toBeInTheDocument()

    // Now resolve the stale Workspace Alpha members request; Alpha Member must NOT overwrite Beta Member
    resolveWsAMembers(
      jsonResponse([
        {
          id: 'ma-1',
          user_id: 'ua-1',
          username: 'alpha_user',
          email: 'alpha@example.com',
          full_name: 'Alpha Stale Member',
          role: 'analyst',
          is_active: true,
          created_at: '2026-12-01T10:00:00Z',
        },
      ]),
    )

    await waitFor(() => {
      expect(screen.getByText('Beta Member')).toBeInTheDocument()
    })
    expect(screen.queryByText('Alpha Stale Member')).not.toBeInTheDocument()
  })
})
