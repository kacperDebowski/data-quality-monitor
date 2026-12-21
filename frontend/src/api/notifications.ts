import { apiClient } from './client'
import type { Notification } from './types'

export interface NotificationListParams {
  database_id?: number
  /** true: unacknowledged only, false: acknowledged only. */
  unread?: boolean
  limit?: number
  offset?: number
}

export async function listNotifications(params: NotificationListParams, signal?: AbortSignal): Promise<Notification[]> {
  const response = await apiClient.get<Notification[]>('/notifications/', { params, signal })
  return response.data
}

export async function acknowledgeNotification(id: number): Promise<Notification> {
  const response = await apiClient.post<Notification>(`/notifications/${id}/ack`)
  return response.data
}
