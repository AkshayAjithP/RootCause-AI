import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiClientError } from '../lib/apiClient'
import { fetchReadiness } from '../lib/healthApi'
import type { ReadinessResponse } from '../types/api'

export type SystemHealthStatus = 'loading' | 'ready' | 'unavailable' | 'error'

export interface UseSystemHealthResult {
  status: SystemHealthStatus
  data: ReadinessResponse | null
  error: ApiClientError | null
  correlationId: string | null
  refetch: () => void
}

export function useSystemHealth(): UseSystemHealthResult {
  const [status, setStatus] = useState<SystemHealthStatus>('loading')
  const [data, setData] = useState<ReadinessResponse | null>(null)
  const [error, setError] = useState<ApiClientError | null>(null)
  const [correlationId, setCorrelationId] = useState<string | null>(null)
  const controllerRef = useRef<AbortController | null>(null)

  const runCheck = useCallback(async () => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller

    setStatus('loading')
    setError(null)

    try {
      const result = await fetchReadiness({ signal: controller.signal })
      if (controller.signal.aborted) {
        return
      }

      setData(result.data)
      setCorrelationId(result.correlationId)
      setStatus(result.data.status === 'ready' ? 'ready' : 'unavailable')
    } catch (err) {
      if (controller.signal.aborted) {
        return
      }

      const apiError =
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              message: 'Unable to check backend status.',
              code: 'NETWORK_ERROR',
            })

      if (apiError.code === 'REQUEST_ABORTED') {
        return
      }

      setData(null)
      setError(apiError)
      setCorrelationId(apiError.correlationId)
      setStatus(
        apiError.code === 'NETWORK_ERROR' ||
          apiError.code === 'SERVICE_UNAVAILABLE' ||
          apiError.status === 503
          ? 'unavailable'
          : 'error',
      )
    }
  }, [])

  useEffect(() => {
    void runCheck()
    return () => {
      controllerRef.current?.abort()
    }
  }, [runCheck])

  return {
    status,
    data,
    error,
    correlationId,
    refetch: () => {
      void runCheck()
    },
  }
}
