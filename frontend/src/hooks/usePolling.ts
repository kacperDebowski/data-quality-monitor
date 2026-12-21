import axios from 'axios'
import { useCallback, useEffect, useRef, useState } from 'react'
import { normalizeError, type ApiError } from '../lib/errors'

export type PollingStatus = 'idle' | 'polling' | 'done' | 'timeout' | 'error'

export interface PollingOptions<T> {
  /** One check; a non-null result ends polling as done. */
  check: (signal: AbortSignal) => Promise<T | null | undefined>
  intervalMs: number
  timeoutMs: number
  onDone?: (result: T) => void
  onTimeout?: () => void
  onError?: (error: ApiError) => void
}

interface PollingRun {
  cancelled: boolean
  deadline: number
  timer?: ReturnType<typeof setTimeout>
  controller?: AbortController
}

/**
 * Polls `check` every `intervalMs` until it returns a result or `timeoutMs` passes. The next check is
 * scheduled only after the previous one settles, so requests never overlap. Each check has its own
 * AbortController; cancel(), a new start() and unmounting abort the request and clear the timer.
 * Used where the API has no task status endpoint (ADR-038): running a rule, profiling.
 */
export function usePolling<T>(options: PollingOptions<T>) {
  const [status, setStatus] = useState<PollingStatus>('idle')
  const optionsRef = useRef(options)
  const runRef = useRef<PollingRun | null>(null)

  useEffect(() => {
    optionsRef.current = options
  })

  const stop = useCallback(() => {
    const run = runRef.current
    if (run) {
      run.cancelled = true
      clearTimeout(run.timer)
      run.controller?.abort()
    }
    runRef.current = null
  }, [])

  useEffect(() => stop, [stop])

  const start = useCallback(() => {
    stop()
    const run: PollingRun = { cancelled: false, deadline: Date.now() + optionsRef.current.timeoutMs }
    runRef.current = run
    setStatus('polling')

    const finish = (next: PollingStatus) => {
      runRef.current = null
      setStatus(next)
    }

    const tick = async () => {
      if (run.cancelled) {
        return
      }
      if (Date.now() >= run.deadline) {
        finish('timeout')
        optionsRef.current.onTimeout?.()
        return
      }
      const controller = new AbortController()
      run.controller = controller
      try {
        const result = await optionsRef.current.check(controller.signal)
        if (run.cancelled) {
          return
        }
        if (result !== null && result !== undefined) {
          finish('done')
          optionsRef.current.onDone?.(result)
          return
        }
      } catch (error) {
        if (run.cancelled || axios.isCancel(error)) {
          return
        }
        finish('error')
        optionsRef.current.onError?.(normalizeError(error))
        return
      }
      run.timer = setTimeout(tick, optionsRef.current.intervalMs)
    }

    run.timer = setTimeout(tick, optionsRef.current.intervalMs)
  }, [stop])

  const cancel = useCallback(() => {
    stop()
    setStatus('idle')
  }, [stop])

  return { status, start, cancel }
}
