import { apiClient } from './client'
import type { Notification, NotificationDelivery } from './types'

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

/** Queues a failed delivery again (steward, admin); 409 unless failed, 503 when the queue is down. */
export async function retryDelivery(id: number): Promise<NotificationDelivery> {
  const response = await apiClient.post<NotificationDelivery>(`/deliveries/${id}/retry`)
  return response.data
}
