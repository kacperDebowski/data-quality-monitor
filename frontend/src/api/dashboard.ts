import { apiClient } from './client'
import type {
  Dashboard,
  DqsSnapshot,
  ExecutionLogResponse,
  ExecutionStatus,
  QualityGroup,
  QualityLevel,
  TrendBucket,
} from './types'

export async function getDashboard(connectionId: number, signal?: AbortSignal): Promise<Dashboard> {
  const response = await apiClient.get<Dashboard>(`/connections/${connectionId}/dashboard`, { signal })
  return response.data
}

export interface ExecutionLogParams {
  status?: ExecutionStatus
  rule_id?: number
  /** ISO timestamps (toISOString()); `to` means execution_time <= to. */
  from?: string
  to?: string
  limit?: number
  offset?: number
}

export async function listExecutions(
  connectionId: number,
  params: ExecutionLogParams,
  signal?: AbortSignal,
): Promise<ExecutionLogResponse> {
  const response = await apiClient.get<ExecutionLogResponse>(`/connections/${connectionId}/executions`, {
    params,
    signal,
  })
  return response.data
}

export interface TrendParams {
  /** ISO timestamps (toISOString()). */
  from: string
  to?: string
  bucket?: TrendBucket
}

export async function getDqsTrend(connectionId: number, params: TrendParams, signal?: AbortSignal): Promise<DqsSnapshot[]> {
  const response = await apiClient.get<DqsSnapshot[]>(`/connections/${connectionId}/dqs/trend`, { params, signal })
  return response.data
}

export async function getQuality(connectionId: number, level: QualityLevel, signal?: AbortSignal): Promise<QualityGroup[]> {
  const response = await apiClient.get<QualityGroup[]>(`/connections/${connectionId}/quality`, {
    params: { level },
    signal,
  })
  return response.data
}
