import { createContext, useContext } from 'react'
import type { Connection } from '../api/types'
import type { ApiError } from '../lib/errors'

export interface ConnectionContextValue {
  connections: Connection[]
  loading: boolean
  error: ApiError | null
  /** Source the screens work on; null when there are no sources. */
  selectedId: number | null
  selected: Connection | null
  select: (id: number) => void
  reload: () => void
}

export const ConnectionContext = createContext<ConnectionContextValue | null>(null)

export function useConnections(): ConnectionContextValue {
  const value = useContext(ConnectionContext)
  if (!value) {
    throw new Error('useConnections must be used inside ConnectionProvider')
  }
  return value
}
