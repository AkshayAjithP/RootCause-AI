import { apiClient, type ApiRequestOptions } from './apiClient'
import type { HealthResponse, ReadinessResponse } from '../types/api'

export function fetchHealth(options?: Omit<ApiRequestOptions, 'method' | 'body'>) {
  return apiClient.get<HealthResponse>('/health', options)
}

export function fetchReadiness(
  options?: Omit<ApiRequestOptions, 'method' | 'body'>,
) {
  return apiClient.get<ReadinessResponse>('/ready', options)
}
