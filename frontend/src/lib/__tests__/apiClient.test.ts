import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiClientError, apiRequest } from '../apiClient'
import { fetchHealth, fetchReadiness } from '../healthApi'

describe('apiClient and healthApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('parses JSON response and extracts X-Correlation-ID on GET /health', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          name: 'RootCause AI',
          version: '0.1.0',
          environment: 'development',
          status: 'healthy',
        }),
        {
          status: 200,
          headers: {
            'Content-Type': 'application/json',
            'X-Correlation-ID': 'corr-health-1',
          },
        },
      ),
    )

    const result = await fetchHealth()

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(result.status).toBe(200)
    expect(result.correlationId).toBe('corr-health-1')
    expect(result.data.status).toBe('healthy')
  })

  it('normalizes structured backend ErrorResponse payloads', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'VALIDATION_ERROR',
            message: 'Request validation failed.',
            correlation_id: 'corr-val-99',
            details: [{ field: 'body.name', message: 'Field required', type: 'missing' }],
          },
        }),
        {
          status: 422,
          headers: {
            'Content-Type': 'application/json',
            'X-Correlation-ID': 'corr-val-99',
          },
        },
      ),
    )

    await expect(apiRequest('/api/v1/sample')).rejects.toMatchObject({
      name: 'ApiClientError',
      status: 422,
      code: 'VALIDATION_ERROR',
      message: 'Request validation failed.',
      correlationId: 'corr-val-99',
      details: [{ field: 'body.name', message: 'Field required', type: 'missing' }],
    })
  })

  it('maps HTTP 503 readiness responses to SERVICE_UNAVAILABLE', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          name: 'RootCause AI',
          version: '0.1.0',
          environment: 'development',
          status: 'not_ready',
          checks: { application: { status: 'unavailable' } },
        }),
        {
          status: 503,
          headers: {
            'Content-Type': 'application/json',
            'X-Correlation-ID': 'corr-ready-503',
          },
        },
      ),
    )

    await expect(fetchReadiness()).rejects.toMatchObject({
      status: 503,
      code: 'SERVICE_UNAVAILABLE',
      correlationId: 'corr-ready-503',
    })
  })

  it('throws REQUEST_TIMEOUT when request exceeds timeoutMs', async () => {
    vi.useFakeTimers()

    vi.spyOn(globalThis, 'fetch').mockImplementation((_url, init) => {
      return new Promise((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          reject(new DOMException('The operation was aborted.', 'AbortError'))
        })
      })
    })

    const promise = apiRequest('/health', { timeoutMs: 250 })
    const assertion = expect(promise).rejects.toMatchObject({
      code: 'REQUEST_TIMEOUT',
      status: null,
    })

    await vi.advanceTimersByTimeAsync(250)
    await assertion
  })

  it('throws REQUEST_ABORTED when cancelled via external AbortSignal', async () => {
    const controller = new AbortController()
    controller.abort()

    await expect(
      apiRequest('/health', { signal: controller.signal }),
    ).rejects.toBeInstanceOf(ApiClientError)

    await expect(
      apiRequest('/health', { signal: controller.signal }),
    ).rejects.toMatchObject({
      code: 'REQUEST_ABORTED',
    })
  })

  it('throws NETWORK_ERROR when fetch rejects due to network failure', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(
      new TypeError('Failed to fetch'),
    )

    await expect(fetchHealth()).rejects.toMatchObject({
      code: 'NETWORK_ERROR',
      status: null,
    })
  })
})
