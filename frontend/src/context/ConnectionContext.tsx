import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { listConnections } from '../api/connections'
import { useResource } from '../hooks/useResource'
import { readStoredConnectionId, resolveSelectedId, storeConnectionId } from './connectionSelection'
import { ConnectionContext, type ConnectionContextValue } from './useConnections'

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const { data, error, loading, reload } = useResource((signal) => listConnections(signal), [])
  const [storedId, setStoredId] = useState<number | null>(readStoredConnectionId)

  const connections = useMemo(() => data ?? [], [data])
  // Derived on every render, so a deleted source is replaced as soon as the list reloads.
  const selectedId = resolveSelectedId(connections, storedId)
  const selected = connections.find((connection) => connection.id === selectedId) ?? null

  const select = useCallback((id: number) => {
    storeConnectionId(id)
    setStoredId(id)
  }, [])

  const value = useMemo<ConnectionContextValue>(
    () => ({ connections, loading, error, selectedId, selected, select, reload }),
    [connections, loading, error, selectedId, selected, select, reload],
  )

  return <ConnectionContext.Provider value={value}>{children}</ConnectionContext.Provider>
}
