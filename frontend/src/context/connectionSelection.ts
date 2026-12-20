import type { Connection } from '../api/types'

const SELECTED_CONNECTION_KEY = 'dqm.connectionId'

/** The stored source if it still exists, otherwise the first one; null when there are no sources. */
export function resolveSelectedId(connections: Pick<Connection, 'id'>[], storedId: number | null): number | null {
  if (storedId !== null && connections.some((connection) => connection.id === storedId)) {
    return storedId
  }
  return connections[0]?.id ?? null
}

export function readStoredConnectionId(): number | null {
  try {
    const value = sessionStorage.getItem(SELECTED_CONNECTION_KEY)
    const id = value === null ? NaN : Number(value)
    return Number.isInteger(id) ? id : null
  } catch {
    return null
  }
}

export function storeConnectionId(id: number | null): void {
  try {
    if (id === null) {
      sessionStorage.removeItem(SELECTED_CONNECTION_KEY)
    } else {
      sessionStorage.setItem(SELECTED_CONNECTION_KEY, String(id))
    }
  } catch {
    // The selection then lasts only until the page is reloaded.
  }
}
