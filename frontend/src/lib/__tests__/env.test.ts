import { describe, expect, it } from 'vitest'
import { parseFrontendEnv } from '../../config/env'

describe('Frontend environment configuration (parseFrontendEnv)', () => {
  it('applies safe development defaults when optional values are omitted', () => {
    const parsed = parseFrontendEnv({})
    expect(parsed).toEqual({
      appName: 'RootCause AI',
      appEnv: 'development',
      apiBaseUrl: 'http://localhost:8000',
      apiTimeoutMs: 8000,
    })
  })

  it('normalizes valid VITE_API_BASE_URL, VITE_API_TIMEOUT_MS, and VITE_APP_ENV', () => {
    const parsed = parseFrontendEnv({
      VITE_APP_NAME: '  RootCause Staging  ',
      VITE_APP_ENV: 'STAGING',
      VITE_API_BASE_URL: 'https://api.staging.example.com///',
      VITE_API_TIMEOUT_MS: '12500.9',
    })

    expect(parsed).toEqual({
      appName: 'RootCause Staging',
      appEnv: 'staging',
      apiBaseUrl: 'https://api.staging.example.com',
      apiTimeoutMs: 12500,
    })
  })

  it('accepts production VITE_APP_ENV', () => {
    const parsed = parseFrontendEnv({
      VITE_APP_ENV: 'production',
      VITE_API_BASE_URL: 'https://api.example.com',
    })
    expect(parsed.appEnv).toBe('production')
  })

  it('supports same-origin root VITE_API_BASE_URL="/"', () => {
    const parsed = parseFrontendEnv({
      VITE_APP_ENV: 'staging',
      VITE_API_BASE_URL: '/',
    })
    expect(parsed.apiBaseUrl).toBe('')
  })

  it('rejects invalid VITE_API_BASE_URL values and protocols', () => {
    expect(() =>
      parseFrontendEnv({ VITE_API_BASE_URL: 'not-a-url' }),
    ).toThrow(/Invalid VITE_API_BASE_URL/i)

    expect(() =>
      parseFrontendEnv({ VITE_API_BASE_URL: 'ftp://api.example.com' }),
    ).toThrow(/Invalid VITE_API_BASE_URL protocol/i)
  })

  it('rejects non-positive or non-numeric VITE_API_TIMEOUT_MS', () => {
    expect(() =>
      parseFrontendEnv({ VITE_API_TIMEOUT_MS: '0' }),
    ).toThrow(/Invalid VITE_API_TIMEOUT_MS/i)

    expect(() =>
      parseFrontendEnv({ VITE_API_TIMEOUT_MS: '-500' }),
    ).toThrow(/Invalid VITE_API_TIMEOUT_MS/i)

    expect(() =>
      parseFrontendEnv({ VITE_API_TIMEOUT_MS: 'abc' }),
    ).toThrow(/Invalid VITE_API_TIMEOUT_MS/i)
  })

  it('rejects unsupported VITE_APP_ENV values', () => {
    expect(() =>
      parseFrontendEnv({ VITE_APP_ENV: 'qa' }),
    ).toThrow(/Invalid VITE_APP_ENV/i)
  })
})
