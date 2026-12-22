import { apiClient } from './client'
import type {
  ChannelTestResult,
  NotificationChannel,
  NotificationChannelCreate,
  NotificationChannelUpdate,
  StatusMessageResponse,
} from './types'

// Webhook channels of a source; every endpoint is admin only (ADR-046, ADR-048).

export async function listChannels(databaseId: number, signal?: AbortSignal): Promise<NotificationChannel[]> {
  const response = await apiClient.get<NotificationChannel[]>(`/connections/${databaseId}/channels`, { signal })
  return response.data
}

export async function createChannel(databaseId: number, payload: NotificationChannelCreate): Promise<NotificationChannel> {
  const response = await apiClient.post<NotificationChannel>(`/connections/${databaseId}/channels`, payload)
  return response.data
}

export async function updateChannel(id: number, changes: NotificationChannelUpdate): Promise<NotificationChannel> {
  const response = await apiClient.patch<NotificationChannel>(`/channels/${id}`, changes)
  return response.data
}

export async function deleteChannel(id: number): Promise<StatusMessageResponse> {
  const response = await apiClient.delete<StatusMessageResponse>(`/channels/${id}`)
  return response.data
}

/** Sends a signed test message; an unreachable receiver is `ok: false`, not an HTTP error. */
export async function sendTestMessage(id: number): Promise<ChannelTestResult> {
  const response = await apiClient.post<ChannelTestResult>(`/channels/${id}/test`)
  return response.data
}
