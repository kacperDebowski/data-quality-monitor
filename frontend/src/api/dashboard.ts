import { apiClient } from './client'
import type { Dashboard } from './types'

export async function getDashboard(connectionId: number, signal?: AbortSignal): Promise<Dashboard> {
  const response = await apiClient.get<Dashboard>(`/connections/${connectionId}/dashboard`, { signal })
  return response.data
}
