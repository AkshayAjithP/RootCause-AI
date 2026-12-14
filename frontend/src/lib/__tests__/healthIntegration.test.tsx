import { StrictMode } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BackendStatusBadge } from '../../components/system/BackendStatusBadge'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'X-Correlation-ID': 'corr-health-1',
    },
  })
}

describe('WP-05 Health API & BackendStatusBadge integration', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('displays API Connected and version on 200 ready under React StrictMode', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        name: 'RootCause AI',
        version: '0.1.0',
        environment: 'test',
        status: 'ready',
        checks: { application: { status: 'ready' } },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <StrictMode>
        <BackendStatusBadge />
      </StrictMode>,
    )

    expect(await screen.findByText('API Connected')).toBeInTheDocument()
    expect(screen.getByText(/v0\.1\.0/)).toBeInTheDocument()
  })

  it('displays API Unavailable on HTTP 503', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse(
        {
          name: 'RootCause AI',
          version: '0.1.0',
          environment: 'test',
          status: 'not_ready',
          checks: { application: { status: 'not_ready' } },
        },
        503,
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(<BackendStatusBadge />)

    expect(await screen.findByText('API Unavailable')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /Retry backend health check/i }),
    ).toBeInTheDocument()
  })

  it('recovers from NETWORK_ERROR to API Connected when Retry is clicked', async () => {
    let failNetwork = true
    const fetchMock = vi.fn(async () => {
      if (failNetwork) {
        throw new TypeError('Failed to fetch')
      }
      return jsonResponse({
        name: 'RootCause AI',
        version: '0.1.0',
        environment: 'test',
        status: 'ready',
        checks: { application: { status: 'ready' } },
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<BackendStatusBadge />)

    expect(await screen.findByText('API Unavailable')).toBeInTheDocument()

    failNetwork = false
    fireEvent.click(
      screen.getByRole('button', { name: /Retry backend health check/i }),
    )

    expect(await screen.findByText('API Connected')).toBeInTheDocument()
  })
})
