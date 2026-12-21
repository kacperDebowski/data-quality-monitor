import { apiClient } from './client'
import type { Dashboard, ExecutionLogResponse, ExecutionStatus } from './types'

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
