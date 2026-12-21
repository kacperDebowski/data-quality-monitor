import { apiClient } from './client'
import type {
  Connection,
  ConnectionCreate,
  ConnectionTestResult,
  ConnectionUpdate,
  SourceSchema,
  StatusMessageResponse,
} from './types'

export async function listConnections(signal?: AbortSignal): Promise<Connection[]> {
  const response = await apiClient.get<Connection[]>('/connections/', { signal })
  return response.data
}

export async function createConnection(payload: ConnectionCreate): Promise<Connection> {
  const response = await apiClient.post<Connection>('/connections/', payload)
  return response.data
}

export async function updateConnection(id: number, changes: ConnectionUpdate): Promise<Connection> {
  const response = await apiClient.patch<Connection>(`/connections/${id}`, changes)
  return response.data
}

export async function deleteConnection(id: number): Promise<StatusMessageResponse> {
  const response = await apiClient.delete<StatusMessageResponse>(`/connections/${id}`)
  return response.data
}

export async function testConnection(id: number): Promise<ConnectionTestResult> {
  const response = await apiClient.post<ConnectionTestResult>(`/connections/${id}/test`)
  return response.data
}

/** Tables and columns of the source (rule editors only); 502 when the source does not respond. */
export async function getSourceSchema(id: number, signal?: AbortSignal): Promise<SourceSchema> {
  const response = await apiClient.get<SourceSchema>(`/connections/${id}/schema`, { signal })
  return response.data
}
