import { describe, expect, it } from 'vitest'
import { SIDE_PANEL_LAYOUTS, panelRevealBehavior, sidePanelQuery } from './layout'

describe('side panel layout', () => {
  it('scrolls only below the breakpoint', () => {
    expect(panelRevealBehavior(1365, 1366, false)).toBe('smooth')
    expect(panelRevealBehavior(1366, 1366, false)).toBeNull()
    expect(panelRevealBehavior(1439, 1440, false)).toBe('smooth')
    expect(panelRevealBehavior(1440, 1440, false)).toBeNull()
  })

  it('scrolls instantly with reduced motion', () => {
    expect(panelRevealBehavior(1024, 1440, true)).toBe('auto')
    expect(panelRevealBehavior(1920, 1440, true)).toBeNull()
  })

  it('builds the media query of a breakpoint', () => {
    expect(sidePanelQuery(1366)).toBe('(min-width: 1366px)')
  })

  it('keeps the Tailwind classes at the breakpoint of each screen', () => {
    for (const layout of Object.values(SIDE_PANEL_LAYOUTS)) {
      const prefix = `min-[${layout.minWidth}px]:`
      for (const className of [...layout.gridClass.split(' '), ...layout.stickyClass.split(' ')]) {
        expect(className.startsWith(prefix)).toBe(true)
      }
    }
  })
})
