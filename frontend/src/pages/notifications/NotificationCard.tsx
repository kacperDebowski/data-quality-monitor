import { useState } from 'react'
import { Link } from 'react-router-dom'
import { acknowledgeNotification } from '../../api/notifications'
import type { Notification, NotificationDelivery, NotificationKind } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Tag, type TagTone } from '../../components/ui/Tag'
import { formatDateTime } from '../../lib/dates'
import { normalizeError } from '../../lib/errors'
import { NOTIFICATION_KIND_LABELS, codeLabel } from '../../lib/labels'
import { isUnread, notificationLink } from '../../lib/notifications'
import { DeliveryList } from './DeliveryList'

const KIND_TONES: Record<NotificationKind, TagTone> = {
  statistical_outlier: 'accent',
  rule_failed: 'warning',
  dqs_below_threshold: 'danger',
}

interface NotificationCardProps {
  notification: Notification
  canAcknowledge: boolean
  onAcknowledged: (notification: Notification) => void
  /** Steward and admin may retry a failed webhook delivery. */
  canRetry: boolean
  onRetried: (delivery: NotificationDelivery) => void
  onRetryConflict: () => void
}

export function NotificationCard({
  notification,
  canAcknowledge,
  onAcknowledged,
  canRetry,
  onRetried,
  onRetryConflict,
}: NotificationCardProps) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const unread = isUnread(notification)
  const link = notificationLink(notification)

  async function handleAcknowledge() {
    setBusy(true)
    setError(null)
    try {
      onAcknowledged(await acknowledgeNotification(notification.id))
    } catch (acknowledgeError) {
      setError(normalizeError(acknowledgeError).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card highlighted={unread} muted={!unread}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <Tag tone={KIND_TONES[notification.kind]} size="md">
              {NOTIFICATION_KIND_LABELS[notification.kind]}
            </Tag>
            <span className="font-mono text-xs text-zinc-400">{codeLabel(notification.kind)}</span>
            <span className="text-xs text-zinc-400">{formatDateTime(notification.created_at)}</span>
          </div>
          <p className={`text-sm ${unread ? 'text-zinc-50' : 'text-zinc-300'}`}>{notification.message}</p>
          {!unread && (
            <span className="text-xs text-zinc-400">Potwierdzono {formatDateTime(notification.acknowledged_at)}</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {link && (
            <Link to={link.to} className="text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200">
              {link.label}
            </Link>
          )}
          {unread && canAcknowledge && (
            <Button size="sm" onClick={handleAcknowledge} disabled={busy}>
              {busy ? 'Potwierdzanie…' : 'Potwierdź'}
            </Button>
          )}
        </div>
      </div>
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      {notification.deliveries.length > 0 && (
        <DeliveryList
          deliveries={notification.deliveries}
          canRetry={canRetry}
          onRetried={onRetried}
          onConflict={onRetryConflict}
        />
      )}
    </Card>
  )
}
