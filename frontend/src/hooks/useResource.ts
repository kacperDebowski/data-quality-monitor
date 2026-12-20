import axios from 'axios'
import { useCallback, useEffect, useMemo, useRef, useState, type DependencyList } from 'react'
import { normalizeError, type ApiError } from '../lib/errors'

export interface Resource<T> {
  data: T | null
  error: ApiError | null
  loading: boolean
  reload: () => void
}

interface RequestToken {
  /** Changes with deps; data of another generation belongs to other parameters (e.g. another source). */
  generation: number
  /** Changes with reload(). */
  version: number
}

interface SettledState<T> {
  data: T | null
  error: ApiError | null
  request: RequestToken | null
}

function sameDeps(a: DependencyList, b: DependencyList): boolean {
  return a.length === b.length && a.every((value, index) => Object.is(value, b[index]))
}

/**
 * Loads data with `fetcher` whenever `deps` change or `reload()` is called. Each request gets its own
 * AbortController: a newer request, a deps change or unmounting aborts the previous one, so a stale
 * response never overwrites newer state. Previous data stays visible during reload(), but not after a
 * deps change, so data of another source is never shown under the new one.
 */
export function useResource<T>(fetcher: (signal: AbortSignal) => Promise<T>, deps: DependencyList): Resource<T> {
  const [trackedDeps, setTrackedDeps] = useState<DependencyList>(deps)
  const [generation, setGeneration] = useState(0)
  const [version, setVersion] = useState(0)
  const [state, setState] = useState<SettledState<T>>({ data: null, error: null, request: null })

  // Adjusting state during render when an input changes (React docs pattern); deps are compared by value.
  if (!sameDeps(trackedDeps, deps)) {
    setTrackedDeps(deps)
    setGeneration((current) => current + 1)
  }

  const fetcherRef = useRef(fetcher)
  useEffect(() => {
    fetcherRef.current = fetcher
  })

  const request = useMemo<RequestToken>(() => ({ generation, version }), [generation, version])

  useEffect(() => {
    const controller = new AbortController()
    fetcherRef.current(controller.signal).then(
      (data) => setState({ data, error: null, request }),
      (error: unknown) => {
        if (axios.isCancel(error) || controller.signal.aborted) {
          return
        }
        setState((previous) => ({
          data: previous.request?.generation === request.generation ? previous.data : null,
          error: normalizeError(error),
          request,
        }))
      },
    )
    return () => controller.abort()
  }, [request])

  const reload = useCallback(() => setVersion((current) => current + 1), [])
  const loading = state.request !== request
  const dataOfCurrentDeps = state.request?.generation === generation ? state.data : null

  return { data: dataOfCurrentDeps, error: loading ? null : state.error, loading, reload }
}
