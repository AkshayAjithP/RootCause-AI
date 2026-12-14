import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider } from '../../app/ThemeContext'
import { AppRouter } from '../../app/router'
import { ErrorBoundary } from '../ui/ErrorBoundary'

function ThrowingChild(): never {
  throw new Error('Simulated render failure')
}

describe('Application shell, routing, theme, and ErrorBoundary', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.classList.remove('dark')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            name: 'RootCause AI',
            version: '0.1.0',
            environment: 'test',
            status: 'ready',
            checks: { application: { status: 'ready' } },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders Overview dashboard, supports sidebar navigation, and toggles theme', async () => {
    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={['/overview']}>
          <AppRouter />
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
          <AppRouter />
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
