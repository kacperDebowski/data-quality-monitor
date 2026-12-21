import type { Notification } from '../api/types'
import { formatInt } from './format'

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

export function replaceNotification(items: Notification[], updated: Notification): Notification[] {
  return items.map((item) => (item.id === updated.id ? updated : item))
}
