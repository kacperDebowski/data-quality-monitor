import { useEffect, useMemo, type ReactNode } from 'react'
import { listNotifications } from '../api/notifications'
import { useConnections } from './useConnections'
import { useResource } from '../hooks/useResource'
import { UnreadCountContext, type UnreadCountValue } from '../hooks/useUnreadCount'
import { NOTIFICATION_LIMIT, unreadLabel } from '../lib/notifications'

const REFRESH_INTERVAL_MS = 60_000

export function UnreadCountProvider({ children }: { children: ReactNode }) {
  const { selectedId } = useConnections()
  const { data, error, loading, reload } = useResource(
    (signal) =>
      selectedId === null
        ? Promise.resolve([])
        : listNotifications({ database_id: selectedId, unread: true, limit: NOTIFICATION_LIMIT }, signal),
    [selectedId],
  )

  // Notifications appear as the worker runs rules, with no push channel (ADR-025), so the badge polls.
  useEffect(() => {
    if (selectedId === null) {
      return
    }
    const timer = setInterval(reload, REFRESH_INTERVAL_MS)
    return () => clearInterval(timer)
  }, [selectedId, reload])

  const count = data ? data.length : null
  const value = useMemo<UnreadCountValue>(
    () => ({ count, label: count === null ? null : unreadLabel(count), loading, error, refresh: reload }),
    [count, loading, error, reload],
  )

  return <UnreadCountContext.Provider value={value}>{children}</UnreadCountContext.Provider>
}
