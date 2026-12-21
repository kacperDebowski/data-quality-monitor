import { apiClient } from './client'
import type { ProfilingQueued, ProfilingRequest, ProfilingResult } from './types'

export async function requestProfiling(connectionId: number, request: ProfilingRequest): Promise<ProfilingQueued> {
  const response = await apiClient.post<ProfilingQueued>(`/connections/${connectionId}/profiling`, request)
  return response.data
}

export interface ProfilingQuery {
  /** Schema-qualified name; a bare name means the public schema. */
  table?: string
  column?: string
}

export async function getProfiling(
  connectionId: number,
  query: ProfilingQuery,
  signal?: AbortSignal,
): Promise<ProfilingResult[]> {
  const response = await apiClient.get<ProfilingResult[]>(`/connections/${connectionId}/profiling`, {
    params: query,
    signal,
  })
  return response.data
}
