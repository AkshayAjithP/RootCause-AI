import { env } from '../config/env'
import type { ApiErrorDetail, ApiErrorResponse } from '../types/api'

export type ApiErrorCode =
  | 'NETWORK_ERROR'
  | 'REQUEST_TIMEOUT'
  | 'REQUEST_ABORTED'
  | 'INVALID_RESPONSE'
  | 'SERVICE_UNAVAILABLE'
  | 'WORKSPACE_CHANGED'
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
  credentials?: RequestCredentials
  skipAuth?: boolean
  skipWorkspace?: boolean
}

export interface ApiAuthHandlers {
  getAccessToken: () => string | null
  getActiveWorkspaceId: () => string | null
  refreshAccessToken: () => Promise<string | null>
  onAuthFailure?: () => void
}

let authHandlers: ApiAuthHandlers | null = null

export function setApiAuthHandlers(handlers: ApiAuthHandlers | null): void {
  authHandlers = handlers
}

const NO_REFRESH_PATHS = new Set([
  '/api/v1/auth/login',
  '/api/v1/auth/refresh',
  '/api/v1/auth/forgot-password',
  '/api/v1/auth/reset-password',
])

function shouldAttemptRefresh(path: string, skipAuth: boolean): boolean {
  if (skipAuth || !authHandlers) {
    return false
  }
  const normalizedPath = path.split('?')[0]
  return !NO_REFRESH_PATHS.has(normalizedPath)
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

async function executeRequest<T>(
  path: string,
  options: ApiRequestOptions,
  overrideToken?: string | null,
  overrideWorkspaceId?: string | null,
): Promise<{ data: T; correlationId: string | null; status: number }> {
  const {
    method = 'GET',
    body,
    headers = {},
    timeoutMs = env.apiTimeoutMs,
    signal: externalSignal,
    baseUrl = env.apiBaseUrl,
    credentials,
    skipAuth = false,
    skipWorkspace = false,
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

  if (!skipAuth && authHandlers) {
    const token =
      overrideToken !== undefined ? overrideToken : authHandlers.getAccessToken()
    if (token && !requestHeaders.Authorization) {
      requestHeaders.Authorization = `Bearer ${token}`
    }
  }

  if (!skipWorkspace && authHandlers) {
    const workspaceId =
      overrideWorkspaceId !== undefined
        ? overrideWorkspaceId
        : authHandlers.getActiveWorkspaceId()
    if (workspaceId && !requestHeaders['X-Workspace-ID']) {
      requestHeaders['X-Workspace-ID'] = workspaceId
    }
  }

  let serializedBody: BodyInit | undefined
  if (body instanceof FormData) {
    serializedBody = body
  } else if (body !== undefined) {
    requestHeaders['Content-Type'] = 'application/json'
    serializedBody = JSON.stringify(body)
  }

  try {
    const fetchPromise = fetch(buildUrl(baseUrl, path), {
      method,
      headers: requestHeaders,
      body: serializedBody,
      signal: controller.signal,
      ...(credentials ? { credentials } : {}),
    })

    const response = await new Promise<Response>((resolve, reject) => {
      if (controller.signal.aborted) {
        reject(new DOMException('Aborted', 'AbortError'))
        return
      }
      const onAbort = () => {
        reject(new DOMException('Aborted', 'AbortError'))
      }
      controller.signal.addEventListener('abort', onAbort, { once: true })
      fetchPromise.then(
        (res) => {
          controller.signal.removeEventListener('abort', onAbort)
          resolve(res)
        },
        (err) => {
          controller.signal.removeEventListener('abort', onAbort)
          reject(err)
        },
      )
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

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<{ data: T; correlationId: string | null; status: number }> {
  const trackWorkspace = !options.skipWorkspace && Boolean(authHandlers)
  const initiatedWorkspaceId = trackWorkspace
    ? (options.headers?.['X-Workspace-ID'] ??
      authHandlers?.getActiveWorkspaceId() ??
      null)
    : undefined

  try {
    return await executeRequest<T>(
      path,
      options,
      undefined,
      initiatedWorkspaceId,
    )
  } catch (error) {
    if (
      error instanceof ApiClientError &&
      error.status === 401 &&
      shouldAttemptRefresh(path, Boolean(options.skipAuth))
    ) {
      const nextToken = (await authHandlers?.refreshAccessToken()) ?? null
      if (!nextToken) {
        throw error
      }

      if (trackWorkspace && authHandlers) {
        const currentWorkspaceId =
          options.headers?.['X-Workspace-ID'] ??
          authHandlers.getActiveWorkspaceId() ??
          null
        if (currentWorkspaceId !== initiatedWorkspaceId) {
          throw new ApiClientError({
            message: 'Active workspace changed while refreshing session.',
            code: 'WORKSPACE_CHANGED',
          })
        }
      }

      return await executeRequest<T>(
        path,
        options,
        nextToken,
        initiatedWorkspaceId,
      )
    }
    throw error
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
  put: <T>(
    path: string,
    body?: unknown,
    options?: Omit<ApiRequestOptions, 'method' | 'body'>,
  ) => apiRequest<T>(path, { ...options, method: 'PUT', body }),
  patch: <T>(
    path: string,
    body?: unknown,
    options?: Omit<ApiRequestOptions, 'method' | 'body'>,
  ) => apiRequest<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(
    path: string,
    options?: Omit<ApiRequestOptions, 'method' | 'body'>,
  ) => apiRequest<T>(path, { ...options, method: 'DELETE' }),
}
