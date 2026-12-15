const DEFAULT_APP_NAME = 'RootCause AI'
const DEFAULT_APP_ENV: FrontendAppEnv = 'development'
const DEFAULT_API_BASE_URL = 'http://localhost:8000'
const DEFAULT_API_TIMEOUT_MS = 8000

export type FrontendAppEnv = 'development' | 'staging' | 'production'

export interface FrontendEnv {
  appName: string
  appEnv: FrontendAppEnv
  apiBaseUrl: string
  apiTimeoutMs: number
}

export interface RawFrontendEnv {
  VITE_APP_NAME?: string
  VITE_APP_ENV?: string
  VITE_API_BASE_URL?: string
  VITE_API_TIMEOUT_MS?: string
}

function parseAppEnv(rawEnv: string | undefined): FrontendAppEnv {
  const normalized = (rawEnv ?? '').trim().toLowerCase()
  if (!normalized) {
    return DEFAULT_APP_ENV
  }
  if (
    normalized === 'development' ||
    normalized === 'staging' ||
    normalized === 'production'
  ) {
    return normalized
  }
  throw new Error(
    `Invalid VITE_APP_ENV "${rawEnv}". Expected "development", "staging", or "production".`,
  )
}

function normalizeBaseUrl(rawUrl: string | undefined): string {
  const trimmed = (rawUrl ?? '').trim()
  if (trimmed === '/') {
    return ''
  }
  const candidate = trimmed || DEFAULT_API_BASE_URL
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

export function parseFrontendEnv(raw: RawFrontendEnv): FrontendEnv {
  return {
    appName: raw.VITE_APP_NAME?.trim() || DEFAULT_APP_NAME,
    appEnv: parseAppEnv(raw.VITE_APP_ENV),
    apiBaseUrl: normalizeBaseUrl(raw.VITE_API_BASE_URL),
    apiTimeoutMs: parseTimeoutMs(raw.VITE_API_TIMEOUT_MS),
  }
}

export const env: FrontendEnv = parseFrontendEnv({
  VITE_APP_NAME: import.meta.env.VITE_APP_NAME,
  VITE_APP_ENV: import.meta.env.VITE_APP_ENV,
  VITE_API_BASE_URL: import.meta.env.VITE_API_BASE_URL,
  VITE_API_TIMEOUT_MS: import.meta.env.VITE_API_TIMEOUT_MS,
})
