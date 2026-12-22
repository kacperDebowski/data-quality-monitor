import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { REDUCED_MOTION_QUERY, panelRevealBehavior } from '../lib/layout'

/** Whether the media query matches now; follows its changes. */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const list = window.matchMedia(query)
      list.addEventListener('change', onChange)
      return () => list.removeEventListener('change', onChange)
    },
    [query],
  )
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches)
}

/**
 * Brings a side panel opened by the user into view when it stands below the table: scrolls to its
 * heading and moves focus there, so a screen reader announces the change. `requestReveal()` is called
 * from the user's action; the reveal happens once, after the render that shows the panel, so opening a
 * page with a selection in its address does not scroll.
 */
export function usePanelReveal<T extends HTMLElement = HTMLHeadingElement>(minWidth: number) {
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const headingRef = useRef<T>(null)
  const pending = useRef(false)
  // Re-renders also when the user picks the already selected row again.
  const [, setRequests] = useState(0)

  useEffect(() => {
    if (!pending.current) {
      return
    }
    pending.current = false
    const heading = headingRef.current
    const behavior = panelRevealBehavior(window.innerWidth, minWidth, reducedMotion)
    if (heading && behavior) {
      heading.scrollIntoView({ block: 'start', behavior })
      heading.focus({ preventScroll: true })
    }
  })

  const requestReveal = useCallback(() => {
    pending.current = true
    setRequests((current) => current + 1)
  }, [])

  return { headingRef, requestReveal }
}
