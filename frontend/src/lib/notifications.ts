import type { DeliveryStatus, Notification, NotificationDelivery } from '../api/types'
import { formatLastAttempt } from './dates'
import { formatInt } from './format'
import { DELIVERY_STATUS_LABELS } from './labels'
import { pluralPl } from './plural'

// Pure helpers of the notifications screen and the unread badge (docs/FRONTEND.md 6.4, 8.8).

/** One page of the list; the badge and the screen both read at most this many notifications. */
export const NOTIFICATION_LIMIT = 100

/** "3", or "99+" when the count exceeds 99 (a full page of 100 may hide even more). */
export function unreadLabel(count: number): string {
  return count > 99 ? '99+' : formatInt(count)
}

export interface NotificationFilters {
  unreadOnly: boolean
  ruleId: number | null
}

export function parseNotificationFilters(params: URLSearchParams): NotificationFilters {
  const ruleId = params.get('rule_id')
  const parsedRuleId = ruleId !== null && /^\d+$/.test(ruleId) ? Number(ruleId) : null
  return {
    unreadOnly: params.get('unread') === 'true',
    ruleId: parsedRuleId !== null && parsedRuleId > 0 ? parsedRuleId : null,
  }
}

export function isUnread(notification: Notification): boolean {
  return notification.acknowledged_at === null
}

/** The rule filter applies first, so the "Nieprzeczytane (n)" counter matches the rule's list. */
export function filterNotifications(items: Notification[], filters: NotificationFilters): Notification[] {
  return items.filter(
    (item) => (filters.ruleId === null || item.rule_id === filters.ruleId) && (!filters.unreadOnly || isUnread(item)),
  )
}

export function countUnread(items: Notification[]): number {
  return items.filter(isUnread).length
}

export interface NotificationLink {
  to: string
  label: string
}

/** Where a notification leads; rule notifications without a rule (deleted) have no link. */
export function notificationLink(notification: Notification): NotificationLink | null {
  switch (notification.kind) {
    case 'statistical_outlier':
      return notification.rule_id === null
        ? null
        : { to: `/executions?rule_id=${notification.rule_id}`, label: 'Wykonanie' }
    case 'rule_failed':
      return notification.rule_id === null ? null : { to: `/rules?highlight=${notification.rule_id}`, label: 'Reguła' }
    case 'dqs_below_threshold':
      return { to: '/dashboard', label: 'Dashboard' }
  }
}

/**
 * Marks the acknowledged notifications; only `acknowledged_at` is taken from the acknowledgement, so
 * deliveries refreshed by polling are not replaced with the older copy.
 */
export function withAcknowledgements(items: Notification[], acknowledged: Notification[]): Notification[] {
  const times = new Map(acknowledged.map((item) => [item.id, item.acknowledged_at]))
  return items.map((item) =>
    item.acknowledged_at === null && times.get(item.id) ? { ...item, acknowledged_at: times.get(item.id) ?? null } : item,
  )
}

// --- Webhook deliveries (ADR-046) ---

/** Delivery states refresh every 3 s after a retry, for at most 120 s: three attempts with 10 s and
 * 60 s pauses and 5 s timeouts take about 85 s. */
export const DELIVERY_POLL_INTERVAL_MS = 3_000
export const DELIVERY_POLL_TIMEOUT_MS = 120_000

export function deliveryStatusLabel(status: DeliveryStatus): string {
  return DELIVERY_STATUS_LABELS[status]
}

/**
 * "3 próby · ostatnia próba 22.12.2026, 10:15". Without an attempt a queued delivery waits for its first
 * one, and a failed one never reached the queue.
 */
export function deliverySummary(delivery: NotificationDelivery): string {
  if (delivery.attempts === 0) {
    return delivery.status === 'pending' ? 'oczekuje na pierwszą próbę' : 'bez prób'
  }
  return `${pluralPl(delivery.attempts, 'próba', 'próby', 'prób')} · ${formatLastAttempt(delivery.last_attempt_at)}`
}

/** Only a failed delivery can be retried (409 otherwise). */
export function canRetryDelivery(delivery: NotificationDelivery): boolean {
  return delivery.status === 'failed'
}

export function hasPendingDeliveries(items: Notification[]): boolean {
  return items.some((item) => item.deliveries.some((delivery) => delivery.status === 'pending'))
}

/** Polling starts on entering the screen only when the loaded list has a queued delivery. */
export function shouldPollOnLoad(items: Notification[] | null): boolean {
  return items !== null && hasPendingDeliveries(items)
}

/**
 * What a failed retry does besides showing the API message: 409 means the delivery is no longer
 * failed (e.g. retried by someone else), so the list is reloaded; after 503 it stays failed.
 */
export function shouldReloadAfterRetryError(status: number | null): boolean {
  return status === 409
}

/** Puts deliveries returned by the API (e.g. by a retry) into their notifications. */
export function withDeliveries(items: Notification[], updated: NotificationDelivery[]): Notification[] {
  if (updated.length === 0) {
    return items
  }
  const byId = new Map(updated.map((delivery) => [delivery.id, delivery]))
  return items.map((item) =>
    item.deliveries.some((delivery) => byId.has(delivery.id))
      ? { ...item, deliveries: item.deliveries.map((delivery) => byId.get(delivery.id) ?? delivery) }
      : item,
  )
}
