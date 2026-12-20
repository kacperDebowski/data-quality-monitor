import { describe, expect, it } from 'vitest'
import { formatDuration, formatInt, formatPercent, formatZ } from './format'

const NBSP = '\u00A0'

describe('formatPercent', () => {
  it('uses one digit by default and a decimal comma', () => {
    expect(formatPercent(0.938)).toBe('93,8%')
    expect(formatPercent(0.9)).toBe('90,0%')
    expect(formatPercent(1)).toBe('100,0%')
  })

  it('uses two digits for thresholds and anomaly ratios', () => {
    expect(formatPercent(0.01, 2)).toBe('1,00%')
    expect(formatPercent(0.0628, 2)).toBe('6,28%')
    expect(formatPercent(0, 2)).toBe('0,00%')
  })

  it('shows a dash for a missing value', () => {
    expect(formatPercent(null)).toBe('—')
    expect(formatPercent(undefined)).toBe('—')
  })
})

describe('formatInt', () => {
  it('groups four-digit numbers with a non-breaking space', () => {
    expect(formatInt(6540)).toBe(`6${NBSP}540`)
    expect(formatInt(48210)).toBe(`48${NBSP}210`)
    expect(formatInt(1284)).toBe(`1${NBSP}284`)
  })

  it('leaves small numbers ungrouped', () => {
    expect(formatInt(0)).toBe('0')
    expect(formatInt(893)).toBe('893')
  })

  it('shows a dash for a missing value', () => {
    expect(formatInt(null)).toBe('—')
  })
})

describe('formatZ', () => {
  it('uses two digits and a typographic minus below 10', () => {
    expect(formatZ(-0.4)).toBe('\u22120,40')
    expect(formatZ(1.123)).toBe('1,12')
    expect(formatZ(0)).toBe('0,00')
  })

  it('uses one digit from 10 up', () => {
    expect(formatZ(16)).toBe('16,0')
    expect(formatZ(-12.34)).toBe('\u221212,3')
  })

  it('does not show a minus for a value that rounds to zero', () => {
    expect(formatZ(-0.001)).toBe('0,00')
  })

  it('shows a dash for a missing value', () => {
    expect(formatZ(null)).toBe('—')
  })
})

describe('formatDuration', () => {
  it('formats milliseconds with grouping', () => {
    expect(formatDuration(412)).toBe('412 ms')
    expect(formatDuration(30012)).toBe(`30${NBSP}012 ms`)
    expect(formatDuration(null)).toBe('—')
  })
})
