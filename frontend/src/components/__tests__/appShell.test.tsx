import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  AuthProvider,
  resetAuthSingleFlightForTests,
} from '../../app/AuthContext'
import { ThemeProvider } from '../../app/ThemeContext'
import { AppRouter } from '../../app/router'
import { ErrorBoundary } from '../ui/ErrorBoundary'

function ThrowingChild(): never {
  throw new Error('Simulated render failure')
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('Application shell, routing, theme, and ErrorBoundary', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.classList.remove('dark')
    resetAuthSingleFlightForTests()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/auth/refresh')) {
          return jsonResponse({
            access_token: 'shell-test-token',
            token_type: 'bearer',
            expires_in: 900,
            must_change_password: false,
            user: {
              id: 'user-shell-1',
              username: 'alex',
              email: 'alex@rootcause.local',
              full_name: 'Alex Morgan',
              is_super_admin: false,
            },
          })
        }
        if (url.endsWith('/api/v1/auth/me')) {
          return jsonResponse({
            user: {
              id: 'user-shell-1',
              username: 'alex',
              email: 'alex@rootcause.local',
              full_name: 'Alex Morgan',
              is_super_admin: false,
            },
            must_change_password: false,
            memberships: [
              {
                workspace_id: 'ws-shell-1',
                workspace_name: 'Acme Finance',
                workspace_slug: 'acme-finance',
                role: 'analyst',
              },
            ],
          })
        }
        return jsonResponse({
          name: 'RootCause AI',
          version: '0.1.0',
          environment: 'test',
          status: 'ready',
          checks: { application: { status: 'ready' } },
        })
      }),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders Overview dashboard, supports sidebar navigation, and toggles theme', async () => {
    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={['/overview']}>
          <AuthProvider>
            <AppRouter />
          </AuthProvider>
        </MemoryRouter>
      </ThemeProvider>,
    )

    expect(await screen.findByText('Welcome back, Alex')).toBeInTheDocument()
    expect(screen.getByText('Total Transactions')).toBeInTheDocument()
    expect(screen.getByText('Recent Exceptions')).toBeInTheDocument()

    // Toggle dark theme
    fireEvent.click(
      screen.getByRole('button', { name: /Switch to dark theme/i }),
    )
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(
      screen.getByRole('button', { name: /Switch to light theme/i }),
    ).toBeInTheDocument()

    // Navigate via sidebar
    fireEvent.click(screen.getByRole('link', { name: 'Data Imports' }))
    expect(
      await screen.findByRole('heading', { name: 'Data Imports' }),
    ).toBeInTheDocument()
  })

  it('renders NotFoundPage on unknown routes', async () => {
    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={['/non-existent-route']}>
          <AuthProvider>
            <AppRouter />
          </AuthProvider>
        </MemoryRouter>
      </ThemeProvider>,
    )

    expect(
      await screen.findByText('We could not find that page'),
    ).toBeInTheDocument()
  })

  it('renders ErrorBoundary fallback when a child component throws', () => {
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      render(
        <ErrorBoundary>
          <ThrowingChild />
        </ErrorBoundary>,
      )

      expect(screen.getByText('Something went wrong')).toBeInTheDocument()
      expect(
        screen.getByRole('button', { name: /Try again/i }),
      ).toBeInTheDocument()
    } finally {
      errorSpy.mockRestore()
    }
  })
})
