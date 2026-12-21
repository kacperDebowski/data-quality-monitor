import { createContext, useContext } from 'react'
import type { ApiError } from '../lib/errors'

export interface UnreadCountValue {
  /** Unacknowledged notifications of the selected source; null before the first response. */
  count: number | null
  /** "3" or "99+"; null like count. */
  label: string | null
  loading: boolean
  error: ApiError | null
  /** Re-reads the count, e.g. after acknowledging a notification. */
  refresh: () => void
}

export const UnreadCountContext = createContext<UnreadCountValue | null>(null)

/** One count shared by the sidebar badge, the dashboard card and the notifications screen. */
export function useUnreadCount(): UnreadCountValue {
  const value = useContext(UnreadCountContext)
  if (!value) {
    throw new Error('useUnreadCount must be used inside UnreadCountProvider')
  }
  return value
}
