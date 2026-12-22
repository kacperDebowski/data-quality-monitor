import { describe, expect, it } from 'vitest'
import { formatDate, formatDateTime, formatDayMonth, formatLastAttempt, formatTime, parseApiDate } from './dates'

describe('parseApiDate', () => {
  it('reads a timestamp without a zone as UTC', () => {
    expect(parseApiDate('2026-12-14T13:02:00').getTime()).toBe(Date.UTC(2026, 11, 14, 13, 2, 0))
  })

  it('keeps an explicit zone', () => {
    expect(parseApiDate('2026-12-14T13:02:00Z').getTime()).toBe(Date.UTC(2026, 11, 14, 13, 2, 0))
    expect(parseApiDate('2026-12-14T14:02:00+01:00').getTime()).toBe(Date.UTC(2026, 11, 14, 13, 2, 0))
  })

  it('accepts fractional seconds', () => {
    expect(parseApiDate('2026-12-14T13:02:00.250').getTime()).toBe(Date.UTC(2026, 11, 14, 13, 2, 0, 250))
  })
})

// Dates are built from local components, so the expectations hold in any time zone of the test machine.
describe('date formats', () => {
  const local = new Date(2026, 11, 14, 14, 2, 0)

  it('formats date and time', () => {
    expect(formatDateTime(local)).toBe('14.12.2026, 14:02')
  })

  it('formats time with seconds', () => {
    expect(formatTime(local)).toBe('14:02:00')
  })

  it('formats the date only', () => {
    expect(formatDate(local)).toBe('14.12.2026')
  })

  it('formats day and month for chart axes', () => {
    expect(formatDayMonth(local)).toBe('14.12')
    expect(formatDayMonth(null)).toBe('—')
  })

  it('parses API strings before formatting', () => {
    const utcString = new Date(2026, 11, 14, 14, 2, 0).toISOString().replace('Z', '')
    expect(formatDateTime(utcString)).toBe('14.12.2026, 14:02')
  })

  it('shows a dash for missing or invalid values', () => {
    expect(formatDateTime(null)).toBe('—')
    expect(formatTime(undefined)).toBe('—')
    expect(formatDate('not a date')).toBe('—')
  })
})

describe('formatLastAttempt', () => {
  it('formats the last delivery attempt in the browser time zone', () => {
    expect(formatLastAttempt(new Date(2026, 11, 22, 10, 15, 0))).toBe('ostatnia próba 22.12.2026, 10:15')
    expect(formatLastAttempt('2026-12-22T10:15:00')).toBe(`ostatnia próba ${formatDateTime('2026-12-22T10:15:00')}`)
  })

  it('says when there was no attempt yet', () => {
    expect(formatLastAttempt(null)).toBe('bez prób')
  })
})
