export interface RootStatusResponse {
  name: string
  status: string
}

export type SubsystemStatus = 'ready' | 'degraded' | 'unavailable'

export interface ComponentStatus {
  status: SubsystemStatus
}

export interface HealthResponse {
  name: string
  version: string
  environment: string
  status: 'healthy'
}

export interface ReadinessResponse {
  name: string
  version: string
  environment: string
  status: 'ready' | 'not_ready'
  checks: Record<string, ComponentStatus>
}

export interface ApiErrorDetail {
  field?: string | null
  message: string
  type?: string | null
}

export interface ApiErrorBody {
  code: string
  message: string
  correlation_id: string
  details?: ApiErrorDetail[] | null
}

export interface ApiErrorResponse {
  error: ApiErrorBody
}
