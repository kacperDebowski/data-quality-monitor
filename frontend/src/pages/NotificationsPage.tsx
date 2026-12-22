import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { listChannels } from '../api/channels'
import { listNotifications } from '../api/notifications'
import { listRules } from '../api/rules'
import type { Connection, Notification, NotificationDelivery } from '../api/types'
import { ADMINS, RULE_EDITORS, hasRole } from '../auth/permissions'
import { useAuth } from '../auth/useAuth'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { Button } from '../components/ui/Button'
import { InlineAlert } from '../components/ui/InlineAlert'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Skeleton } from '../components/ui/Skeleton'
import { Tag } from '../components/ui/Tag'
import { useConnections } from '../context/useConnections'
import { usePanelReveal } from '../hooks/useMediaQuery'
import { usePolling } from '../hooks/usePolling'
import { useResource } from '../hooks/useResource'
import { useUnreadCount } from '../hooks/useUnreadCount'
import { channelCountLabel } from '../lib/channels'
import { SIDE_PANEL_LAYOUTS } from '../lib/layout'
import {
  DELIVERY_POLL_INTERVAL_MS,
  DELIVERY_POLL_TIMEOUT_MS,
  NOTIFICATION_LIMIT,
  countUnread,
  filterNotifications,
  hasPendingDeliveries,
  parseNotificationFilters,
  shouldPollOnLoad,
  withAcknowledgements,
  withDeliveries,
} from '../lib/notifications'
import { ChannelsPanel } from './notifications/ChannelsPanel'
import { NotificationCard } from './notifications/NotificationCard'

const TITLE = 'Powiadomienia'
const PANEL_LAYOUT = SIDE_PANEL_LAYOUTS.notifications
const POLL_TIMEOUT_MESSAGE =
  'Wysyłka nie zakończyła się w ciągu 2 min. Sprawdź, czy worker Celery działa, i odśwież stronę.'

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
  const isAdmin = hasRole(user, ADMINS)
  const { refresh: refreshUnread } = useUnreadCount()
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseNotificationFilters(searchParams)

  const notifications = useResource(
    (signal) => listNotifications({ database_id: connection.id, limit: NOTIFICATION_LIMIT }, signal),
    [connection.id],
  )
  const rules = useResource((signal) => listRules(connection.id, signal), [connection.id])
  // Other roles get 403 from the channel endpoints, so they do not ask for them.
  const channels = useResource(
    (signal) => (isAdmin ? listChannels(connection.id, signal) : Promise.resolve(null)),
    [connection.id, isAdmin],
  )
  const { headingRef: channelsHeadingRef, requestReveal: revealChannels } = usePanelReveal(
    PANEL_LAYOUT.minWidth,
    isAdmin ? 'channels' : null,
  )

  // Acknowledgements and retried deliveries are kept from the API responses until newer data arrives.
  const [acknowledged, setAcknowledged] = useState<Notification[]>([])
  const [retried, setRetried] = useState<NotificationDelivery[]>([])
  // The list as last read by polling; newer than the loaded one.
  const [polled, setPolled] = useState<Notification[] | null>(null)
  const [seenData, setSeenData] = useState(notifications.data)
  if (notifications.data !== seenData) {
    setSeenData(notifications.data)
    setPolled(null)
    setRetried([])
  }
  const [announcement, setAnnouncement] = useState('')
  const [pollingError, setPollingError] = useState<string | null>(null)

  // The API has no task status, so after a retry the list is read again until nothing is queued.
  const polling = usePolling<Notification[]>({
    check: async (signal) => {
      const list = await listNotifications({ database_id: connection.id, limit: NOTIFICATION_LIMIT }, signal)
      setPolled(list)
      setRetried([])
      return hasPendingDeliveries(list) ? null : list
    },
    intervalMs: DELIVERY_POLL_INTERVAL_MS,
    timeoutMs: DELIVERY_POLL_TIMEOUT_MS,
    onDone: () => setAnnouncement('Żadna dostawa nie jest już w kolejce.'),
    onTimeout: () => setPollingError(POLL_TIMEOUT_MESSAGE),
    onError: (error) => setPollingError(`Nie udało się odświeżyć stanu dostaw: ${error.message}`),
  })

  // A delivery may still be queued when the screen opens (a fresh notification or an earlier retry).
  const { start: startPolling } = polling
  useEffect(() => {
    if (shouldPollOnLoad(notifications.data)) {
      startPolling()
    }
  }, [notifications.data, startPolling])

  const items = withDeliveries(withAcknowledgements(polled ?? notifications.data ?? [], acknowledged), retried)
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

  function handleRetried(delivery: NotificationDelivery) {
    setRetried((current) => [...current.filter((item) => item.id !== delivery.id), delivery])
    setPollingError(null)
    setAnnouncement(`Ponowiono dostawę do ${delivery.channel_label}; status: w kolejce.`)
    polling.start()
  }

  function openChannels() {
    revealChannels('channels')
    // Beside the list the panel is already in view, so only the focus moves.
    if (window.innerWidth >= PANEL_LAYOUT.minWidth) {
      const heading = channelsHeadingRef.current
      heading?.focus()
    }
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
              canRetry={canAcknowledge}
              onRetried={handleRetried}
              onRetryConflict={notifications.reload}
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
          <>
            {isAdmin && (
              <Button size="sm" onClick={openChannels}>
                Kanały dostarczania{channels.data ? ` · ${channelCountLabel(channels.data.length)}` : ''}
              </Button>
            )}
            <SegmentedControl<ReadFilter>
              label="Filtr powiadomień"
              options={[
                { value: 'all', label: 'Wszystkie' },
                { value: 'unread', label: notifications.data ? `Nieprzeczytane (${unreadCount})` : 'Nieprzeczytane' },
              ]}
              value={filters.unreadOnly ? 'unread' : 'all'}
              onChange={(value) => updateParams({ unread: value === 'unread' ? 'true' : null })}
            />
          </>
        }
      />
      <div className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${isAdmin ? PANEL_LAYOUT.gridClass : ''}`}>
        <div className="flex min-w-0 flex-col gap-4">
          {polling.status === 'polling' && (
            <p className="text-xs text-zinc-400">Odświeżanie stanu dostaw co 3 s, aż żadna nie będzie w kolejce…</p>
          )}
          {pollingError && (
            <InlineAlert tone="error" onDismiss={() => setPollingError(null)}>
              {pollingError}
            </InlineAlert>
          )}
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
              Ponawianie nieudanych dostaw webhookiem: rola STEWARD lub ADMIN; kanały dostarczania ustawia ADMIN.
            </p>
          </div>
        </div>
        {isAdmin && <ChannelsPanel databaseId={connection.id} channels={channels} headingRef={channelsHeadingRef} />}
      </div>
    </>
  )
}
