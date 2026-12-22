import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { REDUCED_MOTION_QUERY, panelRevealStep } from '../lib/layout'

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
 * heading and moves focus there, so a screen reader announces the change. `requestReveal(key)` is
 * called from the user's action with the key of the picked item; the request waits until the panel
 * shows that item (`selectedKey`) and its heading exists, which for a selection kept in the address is
 * a render after the click. Opening a page with a selection in its address does not reveal the panel.
 */
export function usePanelReveal<K, T extends HTMLElement = HTMLHeadingElement>(minWidth: number, selectedKey: K | null) {
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const headingRef = useRef<T>(null)
  const target = useRef<K | null>(null)
  // Re-renders also when the user picks the already selected item again.
  const [requests, setRequests] = useState(0)

  useEffect(() => {
    const heading = headingRef.current
    const step = panelRevealStep({
      target: target.current,
      selected: selectedKey,
      headingReady: heading !== null,
      viewportWidth: window.innerWidth,
      minWidth,
      reducedMotion,
    })
    if (step.kind === 'wait') {
      return
    }
    target.current = null
    if (step.kind === 'reveal' && heading) {
      heading.scrollIntoView({ block: 'start', behavior: step.behavior })
      heading.focus({ preventScroll: true })
    }
  }, [selectedKey, requests, minWidth, reducedMotion])

  const requestReveal = useCallback((key: K) => {
    target.current = key
    setRequests((current) => current + 1)
  }, [])

  return { headingRef, requestReveal }
}
