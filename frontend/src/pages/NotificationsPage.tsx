import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { listNotifications } from '../api/notifications'
import { listRules } from '../api/rules'
import type { Connection, Notification } from '../api/types'
import { RULE_EDITORS, hasRole } from '../auth/permissions'
import { useAuth } from '../auth/useAuth'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Skeleton } from '../components/ui/Skeleton'
import { Tag } from '../components/ui/Tag'
import { useConnections } from '../context/useConnections'
import { useResource } from '../hooks/useResource'
import { useUnreadCount } from '../hooks/useUnreadCount'
import {
  NOTIFICATION_LIMIT,
  countUnread,
  filterNotifications,
  parseNotificationFilters,
  replaceNotification,
} from '../lib/notifications'
import { NotificationCard } from './notifications/NotificationCard'

const TITLE = 'Powiadomienia'

type ReadFilter = 'all' | 'unread'

function CardSkeleton() {
  return (
    <Card>
      <Skeleton className="h-5 w-72 max-w-full" />
      <Skeleton className="h-4 w-full" />
    </Card>
  )
}

export function NotificationsPage() {
  const { selected, loading, error, connections, reload } = useConnections()

  if (selected) {
    return <SourceNotifications key={selected.id} connection={selected} />
  }

  let content
  if (loading) {
    content = <CardSkeleton />
  } else if (error && connections.length === 0) {
    content = (
      <Card>
        <ErrorState message={error.message} onRetry={reload} />
      </Card>
    )
  } else {
    content = (
      <Card>
        <EmptyState
          title="Brak źródeł danych"
          description="Powiadomienia dotyczą wybranej bazy danych."
          action={
            <Link to="/connections" className="text-[13px] text-sky-300 underline-offset-2 hover:underline">
              Przejdź do baz danych
            </Link>
          }
        />
      </Card>
    )
  }
  return (
    <>
      <PageHeader title={TITLE} />
      {content}
    </>
  )
}

function SourceNotifications({ connection }: { connection: Connection }) {
  const { user } = useAuth()
  const canAcknowledge = hasRole(user, RULE_EDITORS)
  const { refresh: refreshUnread } = useUnreadCount()
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseNotificationFilters(searchParams)

  const notifications = useResource(
    (signal) => listNotifications({ database_id: connection.id, limit: NOTIFICATION_LIMIT }, signal),
    [connection.id],
  )
  const rules = useResource((signal) => listRules(connection.id, signal), [connection.id])
  // Acknowledged cards are replaced with the API response until the next reload brings them anyway.
  const [acknowledged, setAcknowledged] = useState<Notification[]>([])
  const [announcement, setAnnouncement] = useState('')

  const items = acknowledged.reduce(replaceNotification, notifications.data ?? [])
  const ofRule = filterNotifications(items, { unreadOnly: false, ruleId: filters.ruleId })
  const visible = filterNotifications(ofRule, filters)
  const unreadCount = countUnread(ofRule)
  const filteredRule = filters.ruleId !== null ? rules.data?.find((rule) => rule.id === filters.ruleId) : undefined

  function updateParams(changes: Record<string, string | null>) {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [name, value] of Object.entries(changes)) {
          if (value === null) {
            next.delete(name)
          } else {
            next.set(name, value)
          }
        }
        return next
      },
      { replace: true },
    )
  }

  function handleAcknowledged(updated: Notification) {
    setAcknowledged((current) => [...current.filter((item) => item.id !== updated.id), updated])
    // The button disappears with the acknowledgement, so screen readers hear the outcome here.
    setAnnouncement('Potwierdzono powiadomienie.')
    refreshUnread()
  }

  let content
  if (notifications.loading && !notifications.data) {
    content = (
      <>
        <CardSkeleton />
        <CardSkeleton />
        <CardSkeleton />
      </>
    )
  } else if (notifications.error && !notifications.data) {
    content = (
      <Card>
        <ErrorState message={notifications.error.message} onRetry={notifications.reload} />
      </Card>
    )
  } else if (visible.length === 0) {
    content = (
      <Card>
        <EmptyState title={filters.unreadOnly ? 'Brak nieprzeczytanych powiadomień.' : 'Brak powiadomień.'} />
      </Card>
    )
  } else {
    content = (
      <ul className="flex flex-col gap-3">
        {visible.map((notification) => (
          <li key={notification.id}>
            <NotificationCard
              notification={notification}
              canAcknowledge={canAcknowledge}
              onAcknowledged={handleAcknowledged}
            />
          </li>
        ))}
      </ul>
    )
  }

  return (
    <>
      <PageHeader
        context={connection.name}
        title={TITLE}
        actions={
          <SegmentedControl<ReadFilter>
            label="Filtr powiadomień"
            options={[
              { value: 'all', label: 'Wszystkie' },
              { value: 'unread', label: notifications.data ? `Nieprzeczytane (${unreadCount})` : 'Nieprzeczytane' },
            ]}
            value={filters.unreadOnly ? 'unread' : 'all'}
            onChange={(value) => updateParams({ unread: value === 'unread' ? 'true' : null })}
          />
        }
      />
      {filters.ruleId !== null && (
        <div>
          <Tag variant="chip">
            Reguła: {filteredRule?.name ?? `#${filters.ruleId}`}
            <button
              type="button"
              onClick={() => updateParams({ rule_id: null })}
              aria-label="Usuń filtr reguły"
              className="ml-1 cursor-pointer rounded px-1 text-zinc-400 hover:text-zinc-50 focus-visible:outline-2 focus-visible:outline-sky-400"
            >
              ×
            </button>
          </Tag>
        </div>
      )}
      {content}
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
      <div className="flex flex-col gap-1 text-xs text-zinc-400">
        {notifications.data && notifications.data.length >= NOTIFICATION_LIMIT && (
          <p>Pokazano {NOTIFICATION_LIMIT} najnowszych powiadomień.</p>
        )}
        <p>
          Potwierdzanie: rola STEWARD lub ADMIN. Powiadomienia powstają przy zmianie stanu (pierwszy FAILED po SUCCESS,
          pierwszy spadek DQS poniżej progu), więc kolejne wykonania z tym samym wynikiem nie tworzą nowych.
        </p>
      </div>
    </>
  )
}
