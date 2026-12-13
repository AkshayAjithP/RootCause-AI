import { env } from '../config/env'
import type { ApiErrorDetail, ApiErrorResponse } from '../types/api'

export type ApiErrorCode =
  | 'NETWORK_ERROR'
  | 'REQUEST_TIMEOUT'
  | 'REQUEST_ABORTED'
  | 'INVALID_RESPONSE'
  | 'SERVICE_UNAVAILABLE'
  | (string & {})

export class ApiClientError extends Error {
  readonly status: number | null
  readonly code: ApiErrorCode
  readonly correlationId: string | null
  readonly details: ApiErrorDetail[] | null

  constructor(options: {
    message: string
    status?: number | null
    code: ApiErrorCode
    correlationId?: string | null
    details?: ApiErrorDetail[] | null
  }) {
    super(options.message)
    this.name = 'ApiClientError'
    this.status = options.status ?? null
    this.code = options.code
    this.correlationId = options.correlationId ?? null
    this.details = options.details ?? null
  }
}

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  timeoutMs?: number
  signal?: AbortSignal
  baseUrl?: string
}

function buildUrl(baseUrl: string, path: string): string {
  const normalizedBase = baseUrl.replace(/\/+$/, '')
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return `${normalizedBase}${normalizedPath}`
}

function isErrorResponsePayload(value: unknown): value is ApiErrorResponse {
  if (typeof value !== 'object' || value === null || !('error' in value)) {
    return false
  }
  const err = (value as { error?: unknown }).error
  return (
    typeof err === 'object' &&
    err !== null &&
    typeof (err as { code?: unknown }).code === 'string' &&
    typeof (err as { message?: unknown }).message === 'string'
  )
}

async function safeParseJson(response: Response): Promise<unknown> {
  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.toLowerCase().includes('application/json')) {
    return null
  }
  try {
    return await response.json()
  } catch {
    return null
  }
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<{ data: T; correlationId: string | null; status: number }> {
  const {
    method = 'GET',
    body,
    headers = {},
    timeoutMs = env.apiTimeoutMs,
    signal: externalSignal,
    baseUrl = env.apiBaseUrl,
  } = options

  const controller = new AbortController()
  let timedOut = false

  const timeoutId = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  const handleExternalAbort = () => {
    controller.abort()
  }

  if (externalSignal) {
    if (externalSignal.aborted) {
      clearTimeout(timeoutId)
      throw new ApiClientError({
        message: 'Request was cancelled.',
        code: 'REQUEST_ABORTED',
      })
    }
    externalSignal.addEventListener('abort', handleExternalAbort, { once: true })
  }

  const requestHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...headers,
  }

  let serializedBody: string | undefined
  if (body !== undefined) {
    requestHeaders['Content-Type'] = 'application/json'
    serializedBody = JSON.stringify(body)
  }

  try {
    const response = await fetch(buildUrl(baseUrl, path), {
      method,
      headers: requestHeaders,
      body: serializedBody,
      signal: controller.signal,
    })

    const correlationId = response.headers.get('X-Correlation-ID')
    const payload = await safeParseJson(response)

    if (!response.ok) {
      if (isErrorResponsePayload(payload)) {
        throw new ApiClientError({
          status: response.status,
          code: payload.error.code,
          message: payload.error.message,
          correlationId: payload.error.correlation_id || correlationId,
          details: payload.error.details ?? null,
        })
      }

      if (response.status === 503) {
        throw new ApiClientError({
          status: 503,
          code: 'SERVICE_UNAVAILABLE',
          message: 'Backend service is currently not ready.',
          correlationId,
        })
      }

      throw new ApiClientError({
        status: response.status,
        code: `HTTP_${response.status}`,
        message: `Request failed with status ${response.status}.`,
        correlationId,
      })
    }

    if (payload === null) {
      throw new ApiClientError({
        status: response.status,
        code: 'INVALID_RESPONSE',
        message: 'Received an unexpected non-JSON response from the server.',
        correlationId,
      })
    }

    return {
      data: payload as T,
      correlationId,
      status: response.status,
    }
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error
    }

    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiClientError({
        message: timedOut
          ? `Request timed out after ${timeoutMs}ms.`
          : 'Request was cancelled.',
        code: timedOut ? 'REQUEST_TIMEOUT' : 'REQUEST_ABORTED',
      })
    }

    if (error instanceof Error && error.name === 'AbortError') {
      throw new ApiClientError({
        message: timedOut
          ? `Request timed out after ${timeoutMs}ms.`
          : 'Request was cancelled.',
        code: timedOut ? 'REQUEST_TIMEOUT' : 'REQUEST_ABORTED',
      })
    }

    throw new ApiClientError({
      message:
        'Unable to reach the backend service. Please verify the server is running.',
      code: 'NETWORK_ERROR',
    })
  } finally {
    clearTimeout(timeoutId)
    externalSignal?.removeEventListener('abort', handleExternalAbort)
  }
}

export const apiClient = {
  get: <T>(path: string, options?: Omit<ApiRequestOptions, 'method' | 'body'>) =>
    apiRequest<T>(path, { ...options, method: 'GET' }),
  post: <T>(
    path: string,
    body?: unknown,
    options?: Omit<ApiRequestOptions, 'method' | 'body'>,
  ) => apiRequest<T>(path, { ...options, method: 'POST', body }),
}
