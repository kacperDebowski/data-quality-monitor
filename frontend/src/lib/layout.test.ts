import { describe, expect, it } from 'vitest'
import { SIDE_PANEL_LAYOUTS, panelRevealBehavior, panelRevealStep, sidePanelQuery } from './layout'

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

describe('panelRevealStep', () => {
  const base = { target: 7, selected: 7, headingReady: true, viewportWidth: 1280, minWidth: 1366, reducedMotion: false }

  it('waits without a request', () => {
    expect(panelRevealStep({ ...base, target: null })).toEqual({ kind: 'wait' })
  })

  it('waits until the panel shows the picked item', () => {
    expect(panelRevealStep({ ...base, selected: null })).toEqual({ kind: 'wait' })
    expect(panelRevealStep({ ...base, selected: 6 })).toEqual({ kind: 'wait' })
    expect(panelRevealStep({ ...base, headingReady: false })).toEqual({ kind: 'wait' })
  })

  it('drops the request without scrolling when the panel stands beside the table', () => {
    expect(panelRevealStep({ ...base, viewportWidth: 1366 })).toEqual({ kind: 'done' })
    expect(panelRevealStep({ ...base, viewportWidth: 1440, minWidth: 1440 })).toEqual({ kind: 'done' })
  })

  it('reveals the panel below the table', () => {
    expect(panelRevealStep({ ...base, viewportWidth: 1365 })).toEqual({ kind: 'reveal', behavior: 'smooth' })
    expect(panelRevealStep({ ...base, viewportWidth: 1024, reducedMotion: true })).toEqual({
      kind: 'reveal',
      behavior: 'auto',
    })
  })

  it('compares text keys', () => {
    expect(panelRevealStep({ ...base, target: 'email', selected: 'email' })).toEqual({
      kind: 'reveal',
      behavior: 'smooth',
    })
    expect(panelRevealStep({ ...base, target: 'email', selected: 'pesel' })).toEqual({ kind: 'wait' })
  })
})
