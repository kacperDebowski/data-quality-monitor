import { describe, expect, it } from 'vitest'
import type { Notification } from '../api/types'
import {
  countUnread,
  filterNotifications,
  notificationLink,
  parseNotificationFilters,
  replaceNotification,
  unreadLabel,
} from './notifications'

function notification(id: number, overrides: Partial<Notification> = {}): Notification {
  return {
    id,
    database_id: 1,
    rule_id: 7,
    kind: 'rule_failed',
    message: 'Reguła nie przeszła.',
    created_at: '2026-12-14T13:02:00',
    acknowledged_at: null,
    ...overrides,
  }
}

describe('unreadLabel', () => {
  it('caps the badge at 99+', () => {
    expect(unreadLabel(0)).toBe('0')
    expect(unreadLabel(99)).toBe('99')
    expect(unreadLabel(100)).toBe('99+')
  })
})

describe('notification filters', () => {
  it('reads the address', () => {
    expect(parseNotificationFilters(new URLSearchParams('unread=true&rule_id=7'))).toEqual({ unreadOnly: true, ruleId: 7 })
    expect(parseNotificationFilters(new URLSearchParams('unread=1&rule_id=x'))).toEqual({ unreadOnly: false, ruleId: null })
  })

  it('filters by rule and read state', () => {
    const items = [
      notification(1),
      notification(2, { acknowledged_at: '2026-12-14T14:00:00' }),
      notification(3, { rule_id: 8 }),
      notification(4, { kind: 'dqs_below_threshold', rule_id: null }),
    ]
    const ids = (list: Notification[]) => list.map((item) => item.id)
    expect(ids(filterNotifications(items, { unreadOnly: false, ruleId: null }))).toEqual([1, 2, 3, 4])
    expect(ids(filterNotifications(items, { unreadOnly: true, ruleId: null }))).toEqual([1, 3, 4])
    expect(ids(filterNotifications(items, { unreadOnly: false, ruleId: 7 }))).toEqual([1, 2])
    expect(ids(filterNotifications(items, { unreadOnly: true, ruleId: 7 }))).toEqual([1])
    expect(countUnread(items)).toBe(3)
  })
})

describe('notificationLink', () => {
  it('leads to the screen of the notification kind', () => {
    expect(notificationLink(notification(1, { kind: 'statistical_outlier' }))).toEqual({
      to: '/executions?rule_id=7',
      label: 'Wykonanie',
    })
    expect(notificationLink(notification(2))).toEqual({ to: '/rules?highlight=7', label: 'Reguła' })
    expect(notificationLink(notification(3, { kind: 'dqs_below_threshold', rule_id: null }))).toEqual({
      to: '/dashboard',
      label: 'Dashboard',
    })
  })

  it('has no rule link without a rule', () => {
    expect(notificationLink(notification(1, { rule_id: null }))).toBeNull()
    expect(notificationLink(notification(2, { kind: 'statistical_outlier', rule_id: null }))).toBeNull()
  })
})

describe('replaceNotification', () => {
  it('swaps in the acknowledged notification', () => {
    const acknowledged = notification(2, { acknowledged_at: '2026-12-14T14:00:00' })
    expect(replaceNotification([notification(1), notification(2)], acknowledged)).toEqual([notification(1), acknowledged])
  })
})
