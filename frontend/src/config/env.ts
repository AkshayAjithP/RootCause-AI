const DEFAULT_APP_NAME = 'RootCause AI'
const DEFAULT_API_BASE_URL = 'http://localhost:8000'
const DEFAULT_API_TIMEOUT_MS = 8000

export interface FrontendEnv {
  appName: string
  apiBaseUrl: string
  apiTimeoutMs: number
}

function normalizeBaseUrl(rawUrl: string | undefined): string {
  const candidate = (rawUrl ?? '').trim() || DEFAULT_API_BASE_URL
  let parsed: URL
  try {
    parsed = new URL(candidate)
  } catch {
    throw new Error(
      `Invalid VITE_API_BASE_URL "${candidate}". Expected an http(s) origin URL.`,
    )
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error(
      `Invalid VITE_API_BASE_URL protocol "${parsed.protocol}". Expected http: or https:.`,
    )
  }

  return candidate.replace(/\/+$/, '')
}

function parseTimeoutMs(rawTimeout: string | undefined): number {
  if (!rawTimeout || !rawTimeout.trim()) {
    return DEFAULT_API_TIMEOUT_MS
  }
  const parsed = Number(rawTimeout)
  if (!Number.isFinite(parsed) || parsed <= 0) {
    throw new Error(
      `Invalid VITE_API_TIMEOUT_MS "${rawTimeout}". Expected a positive number.`,
    )
  }
  return Math.floor(parsed)
}

export const env: FrontendEnv = {
  appName: import.meta.env.VITE_APP_NAME?.trim() || DEFAULT_APP_NAME,
  apiBaseUrl: normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL),
  apiTimeoutMs: parseTimeoutMs(import.meta.env.VITE_API_TIMEOUT_MS),
}
