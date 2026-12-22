export interface SidePanelLayout {
  /** Viewport width from which the side panel stands beside the table instead of below it. */
  minWidth: number
  /** Classes of the page grid that place the panel beside the table. */
  gridClass: string
  /** Classes of the panel that keep it in view while the table scrolls. */
  stickyClass: string
}

// The single place of the side panel breakpoints (ADR-042). Classes are literal, so that Tailwind
// generates them; a test checks that they use the same width as `minWidth`.
export const SIDE_PANEL_LAYOUTS = {
  rules: {
    minWidth: 1440,
    gridClass: 'min-[1440px]:grid-cols-[minmax(0,1fr)_320px]',
    stickyClass:
      'min-[1440px]:sticky min-[1440px]:top-6 min-[1440px]:max-h-[calc(100vh-3rem)] min-[1440px]:overflow-y-auto',
  },
  users: {
    minWidth: 1440,
    gridClass: 'min-[1440px]:grid-cols-[minmax(0,1fr)_320px]',
    stickyClass: 'min-[1440px]:sticky min-[1440px]:top-6',
  },
  executions: {
    minWidth: 1366,
    gridClass: 'min-[1366px]:grid-cols-[minmax(0,1fr)_320px]',
    stickyClass:
      'min-[1366px]:sticky min-[1366px]:top-6 min-[1366px]:max-h-[calc(100vh-3rem)] min-[1366px]:overflow-y-auto',
  },
  profiling: {
    minWidth: 1366,
    gridClass: 'min-[1366px]:grid-cols-[minmax(0,1fr)_300px]',
    stickyClass: 'min-[1366px]:sticky min-[1366px]:top-6',
  },
} as const satisfies Record<string, SidePanelLayout>

export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'

export function sidePanelQuery(minWidth: number): string {
  return `(min-width: ${minWidth}px)`
}

/**
 * How to scroll a just opened side panel into view: not at all when it stands beside the table,
 * otherwise instantly with reduced motion and smoothly without it.
 */
export function panelRevealBehavior(
  viewportWidth: number,
  minWidth: number,
  reducedMotion: boolean,
): ScrollBehavior | null {
  if (viewportWidth >= minWidth) {
    return null
  }
  return reducedMotion ? 'auto' : 'smooth'
}
