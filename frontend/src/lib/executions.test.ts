import { describe, expect, it } from 'vitest'
import type { Execution, Rule } from '../api/types'
import {
  baselineStats,
  dateRangeError,
  dayEndIso,
  dayStartIso,
  executionHeadline,
  executionTarget,
  formatPercentagePoints,
  pageRangeLabel,
  parseExecutionFilters,
} from './executions'

const NBSP = '\u00A0'

function execution(id: number, minute: number, overrides: Partial<Execution> = {}): Execution {
  return {
    id,
    rule_id: 1,
    execution_time: `2026-12-14T12:${String(minute).padStart(2, '0')}:00`,
    status: 'success',
    trigger: 'scheduled',
    anomaly_count: 1,
    rows_scanned: 100,
    duration_ms: 10,
    anomaly_ratio: 0.01,
    zscore: null,
    is_outlier: false,
    error_message: null,
    ...overrides,
  }
}

describe('parseExecutionFilters', () => {
  it('reads valid parameters', () => {
    const params = new URLSearchParams('status=failed&rule_id=7&from=2026-12-01&to=2026-12-14&page=3&execution=42')
    expect(parseExecutionFilters(params)).toEqual({
      status: 'failed',
      ruleId: 7,
      from: '2026-12-01',
      to: '2026-12-14',
      page: 3,
      executionId: 42,
    })
  })

  it('ignores invalid values', () => {
    const params = new URLSearchParams('status=FAILED&rule_id=-1&from=2026-02-31&to=14.12.2026&page=0&execution=abc')
    expect(parseExecutionFilters(params)).toEqual({
      status: null,
      ruleId: null,
      from: null,
      to: null,
      page: 1,
      executionId: null,
    })
  })
})

describe('day range', () => {
  it('covers the whole day in the browser time zone', () => {
    expect(dayStartIso('2026-12-14')).toBe(new Date(2026, 11, 14, 0, 0, 0, 0).toISOString())
    expect(dayEndIso('2026-12-14')).toBe(new Date(2026, 11, 14, 23, 59, 59, 999).toISOString())
    expect(dayStartIso('bad')).toBeUndefined()
    expect(dayEndIso('2026-13-01')).toBeUndefined()
  })

  it('rejects a start after the end', () => {
    expect(dateRangeError('2026-12-15', '2026-12-14')).toBe('Data „Od” nie może być późniejsza niż „Do”.')
    expect(dateRangeError('2026-12-14', '2026-12-14')).toBeNull()
    expect(dateRangeError(null, '2026-12-14')).toBeNull()
  })
})

describe('pageRangeLabel', () => {
  it('shows the range of the page', () => {
    expect(pageRangeLabel(1, 10, 1284)).toBe(`1\u201310 z 1${NBSP}284`)
    expect(pageRangeLabel(129, 10, 1284)).toBe(`1${NBSP}281\u20131${NBSP}284 z 1${NBSP}284`)
    expect(pageRangeLabel(1, 10, 0)).toBe('0 z 0')
    expect(pageRangeLabel(5, 10, 12)).toBe('0 z 12')
  })
})

describe('execution target', () => {
  const builtIn = {
    rule_type: 'built_in' as const,
    check_type: 'regex' as const,
    target_table: 'public.customers',
    target_column: 'email',
  }

  it('describes built-in and custom SQL targets', () => {
    expect(executionTarget(builtIn, null)).toBe('customers.email')
    expect(
      executionTarget({ rule_type: 'custom_sql', check_type: null, target_table: 'public.orders', target_column: null }, null),
    ).toBe('orders · CUSTOM_SQL')
  })

  it('adds the reference of a foreign key from the rule', () => {
    const entry = { ...builtIn, check_type: 'foreign_key' as const, target_table: 'public.orders', target_column: 'customer_id' }
    const rule = {
      check_type: 'foreign_key',
      parameters: { ref_table: 'public.customers', ref_column: 'id' },
    } as Rule
    expect(executionTarget(entry, rule)).toBe('orders.customer_id \u2192 customers.id')
    expect(executionTarget(entry, undefined)).toBe('orders.customer_id')
  })

  it('builds the headline of the details panel', () => {
    expect(executionHeadline(builtIn)).toBe('REGEX · public.customers.email')
  })

  it('formats percentage points', () => {
    expect(formatPercentagePoints(0.0022)).toBe(`0,22${NBSP}pp`)
    expect(formatPercentagePoints(null)).toBeNull()
  })
})

describe('baselineStats', () => {
  it('uses the 20 newest previous executions and the sample standard deviation', () => {
    // 25 previous executions with ratios 0.01 ... 0.25; the 20 newest are 0.06 ... 0.25.
    const history = Array.from({ length: 25 }, (_, index) =>
      execution(index + 1, index, { anomaly_ratio: (index + 1) / 100 }),
    )
    const selected = execution(26, 30, { anomaly_ratio: 0.9 })
    const stats = baselineStats([selected, ...history].reverse(), selected)
    const expected = Array.from({ length: 20 }, (_, index) => (index + 6) / 100)
    const expectedMean = expected.reduce((sum, value) => sum + value, 0) / 20
    const expectedStd = Math.sqrt(expected.reduce((sum, value) => sum + (value - expectedMean) ** 2, 0) / 19)

    expect(stats.values).toEqual(expected)
    expect(stats.enough).toBe(true)
    expect(stats.mean).toBeCloseTo(0.155, 10)
    expect(stats.stdDev).toBeCloseTo(expectedStd, 10)
  })

  it('skips errors, missing ratios and executions after the selected one', () => {
    const selected = execution(10, 30)
    const history = [
      execution(11, 40, { anomaly_ratio: 0.5 }),
      execution(9, 29, { status: 'error', anomaly_ratio: null }),
      execution(8, 28, { anomaly_ratio: null }),
      execution(7, 27, { anomaly_ratio: 0.02 }),
      execution(6, 26, { anomaly_ratio: 0.03 }),
    ]
    expect(baselineStats(history, selected).values).toEqual([0.03, 0.02])
  })

  it('has no mean and deviation below five executions', () => {
    const selected = execution(10, 30)
    const history = [1, 2, 3, 4].map((id) => execution(id, id))
    expect(baselineStats(history, selected)).toEqual({
      values: [0.01, 0.01, 0.01, 0.01],
      mean: null,
      stdDev: null,
      enough: false,
    })
  })
})
