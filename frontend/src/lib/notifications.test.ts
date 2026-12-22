import { describe, expect, it } from 'vitest'
import type { Notification, NotificationDelivery } from '../api/types'
import { formatDateTime } from './dates'
import {
  canRetryDelivery,
  countUnread,
  deliveryStatusLabel,
  deliverySummary,
  filterNotifications,
  hasPendingDeliveries,
  notificationLink,
  parseNotificationFilters,
  shouldPollOnLoad,
  shouldReloadAfterRetryError,
  unreadLabel,
  withAcknowledgements,
  withDeliveries,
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
    deliveries: [],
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

function delivery(id: number, overrides: Partial<NotificationDelivery> = {}): NotificationDelivery {
  return {
    id,
    channel_id: 3,
    channel_label: 'https://hooks.example.com',
    status: 'failed',
    attempts: 3,
    last_attempt_at: '2026-12-22T10:15:00',
    error_message: 'Odbiorca zwrócił kod HTTP 500.',
    ...overrides,
  }
}

describe('withAcknowledgements', () => {
  it('takes only the acknowledgement time', () => {
    const fresh = notification(2, { deliveries: [delivery(5, { status: 'sent' })] })
    const acknowledged = notification(2, { acknowledged_at: '2026-12-14T14:00:00', deliveries: [delivery(5)] })

    expect(withAcknowledgements([notification(1), fresh], [acknowledged])).toEqual([
      notification(1),
      { ...fresh, acknowledged_at: '2026-12-14T14:00:00' },
    ])
  })

  it('keeps a notification acknowledged on the server', () => {
    const server = notification(2, { acknowledged_at: '2026-12-14T13:30:00' })
    const local = notification(2, { acknowledged_at: '2026-12-14T14:00:00' })
    expect(withAcknowledgements([server], [local])).toEqual([server])
  })
})

describe('deliveries', () => {
  it('labels every status in words', () => {
    expect(deliveryStatusLabel('sent')).toBe('Dostarczono')
    expect(deliveryStatusLabel('pending')).toBe('W kolejce')
    expect(deliveryStatusLabel('failed')).toBe('Nie udało się dostarczyć')
  })

  it('summarises attempts with the Polish plural and the last attempt time', () => {
    const time = formatDateTime('2026-12-22T10:15:00')
    expect(deliverySummary(delivery(1, { status: 'sent', attempts: 1 }))).toBe(`1 próba · ostatnia próba ${time}`)
    expect(deliverySummary(delivery(1, { status: 'failed', attempts: 3 }))).toBe(`3 próby · ostatnia próba ${time}`)
    expect(deliverySummary(delivery(1, { attempts: 5 }))).toBe(`5 prób · ostatnia próba ${time}`)
  })

  it('describes a delivery without an attempt by its status', () => {
    expect(deliverySummary(delivery(1, { status: 'pending', attempts: 0, last_attempt_at: null }))).toBe(
      'oczekuje na pierwszą próbę',
    )
    expect(deliverySummary(delivery(1, { status: 'failed', attempts: 0, last_attempt_at: null }))).toBe('bez prób')
  })

  it('allows retrying only a failed delivery', () => {
    expect(canRetryDelivery(delivery(1))).toBe(true)
    expect(canRetryDelivery(delivery(1, { status: 'pending' }))).toBe(false)
    expect(canRetryDelivery(delivery(1, { status: 'sent' }))).toBe(false)
  })

  it('finds queued deliveries', () => {
    expect(hasPendingDeliveries([notification(1), notification(2, { deliveries: [delivery(5)] })])).toBe(false)
    expect(hasPendingDeliveries([notification(2, { deliveries: [delivery(5, { status: 'pending' })] })])).toBe(true)
  })

  it('polls on load only when something is queued', () => {
    expect(shouldPollOnLoad(null)).toBe(false)
    expect(shouldPollOnLoad([])).toBe(false)
    expect(shouldPollOnLoad([notification(1), notification(2, { deliveries: [delivery(5, { status: 'sent' })] })])).toBe(
      false,
    )
    expect(shouldPollOnLoad([notification(2, { deliveries: [delivery(5, { status: 'pending' })] })])).toBe(true)
  })

  it('reloads the list after a 409 retry, not after a 503', () => {
    expect(shouldReloadAfterRetryError(409)).toBe(true)
    expect(shouldReloadAfterRetryError(503)).toBe(false)
    expect(shouldReloadAfterRetryError(null)).toBe(false)
  })

  it('puts updated deliveries into their notifications', () => {
    const items = [notification(1, { deliveries: [delivery(4)] }), notification(2, { deliveries: [delivery(5), delivery(6)] })]
    const retried = delivery(6, { status: 'pending', attempts: 0, error_message: null })

    const result = withDeliveries(items, [retried])

    expect(result[0]).toBe(items[0])
    expect(result[1].deliveries).toEqual([delivery(5), retried])
    expect(withDeliveries(items, [])).toBe(items)
  })
})
