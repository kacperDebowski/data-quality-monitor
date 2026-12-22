import { describe, expect, it } from 'vitest'
import type { DqsSnapshot, Execution, RuleListItem } from '../api/types'
import {
  activeRulesByDimension,
  attentionCaption,
  categoryRows,
  isBelowThreshold,
  alertLabelPlacements,
  parseTrendRange,
  rulesNeedingAttention,
  scoredRulesCaption,
  statusSegments,
  trendDomainMin,
  trendPoints,
  trendQuery,
} from './dashboard'

function snapshot(day: number, dqs: number, dqsMin: number | null = null): DqsSnapshot {
  return {
    computed_at: `2026-12-${String(day).padStart(2, '0')}T23:00:00`,
    dqs,
    dimension_scores: {},
    dqs_min: dqsMin,
  }
}

function execution(id: number, time: string, overrides: Partial<Execution> = {}): Execution {
  return {
    id,
    rule_id: id,
    execution_time: time,
    status: 'failed',
    trigger: 'scheduled',
    anomaly_count: 63,
    rows_scanned: 1000,
    duration_ms: 10,
    anomaly_ratio: 0.063,
    zscore: 0.85,
    is_outlier: false,
    error_message: null,
    ...overrides,
  }
}

function rule(id: number, overrides: Partial<RuleListItem> = {}): RuleListItem {
  return {
    id,
    database_id: 1,
    name: `Reguła ${id}`,
    description: null,
    rule_type: 'built_in',
    check_type: 'null_check',
    target_table: 'public.customers',
    target_column: 'pesel',
    parameters: {},
    custom_sql: null,
    total_sql: null,
    max_anomaly_ratio: 0.01,
    weight: 1,
    interval_minutes: null,
    is_active: true,
    dimension: 'completeness',
    next_run_at: null,
    created_at: '2026-12-01T10:00:00',
    last_execution: null,
    ...overrides,
  }
}

describe('trend query', () => {
  const now = new Date('2026-12-14T13:47:12.345Z')

  it('aligns 7 days to whole UTC hours, at most 168 buckets', () => {
    expect(trendQuery(7, now)).toEqual({ from: '2026-12-07T14:00:00.000Z', bucket: 'hour' })
  })

  it('aligns 30 and 90 days to whole UTC days, at most 30 and 90 buckets', () => {
    expect(trendQuery(30, now)).toEqual({ from: '2026-11-15T00:00:00.000Z', bucket: 'day' })
    expect(trendQuery(90, now)).toEqual({ from: '2026-09-16T00:00:00.000Z', bucket: 'day' })
  })

  it('reads the range from the address with 30 days as default', () => {
    expect(parseTrendRange('90')).toBe(90)
    expect(parseTrendRange('14')).toBe(30)
    expect(parseTrendRange(null)).toBe(30)
  })
})

describe('trend points', () => {
  it('marks a fall below the threshold after a value at or above it', () => {
    const points = trendPoints([snapshot(1, 0.95), snapshot(2, 0.9), snapshot(3, 0.887), snapshot(4, 0.86)], 0.9)
    expect(points.map((point) => point.alert)).toEqual([null, null, 0.887, null])
    expect(points[0].time).toBe(Date.UTC(2026, 11, 1, 23))
  })

  it('uses the bucket minimum and never marks the first point', () => {
    // Day 2 recovers from a day that ended below the threshold, so its dip is not a new crossing;
    // day 3 dips within the day after ending day 2 above it.
    const points = trendPoints([snapshot(1, 0.8), snapshot(2, 0.95, 0.85), snapshot(3, 0.96, 0.85)], 0.9)
    expect(points.map((point) => point.alert)).toEqual([null, null, 0.85])
  })

  it('marks nothing without a threshold', () => {
    expect(trendPoints([snapshot(1, 0.95), snapshot(2, 0.5)], null).every((point) => point.alert === null)).toBe(true)
  })

  it('starts the axis at the multiple of 5 pp below the data and the threshold', () => {
    expect(trendDomainMin([snapshot(1, 0.938), snapshot(2, 0.95, 0.887)], 0.9)).toBe(0.85)
    expect(trendDomainMin([snapshot(1, 0.938)], 0.8)).toBe(0.8)
    expect(trendDomainMin([snapshot(1, 0.29)], null)).toBe(0.25)
    expect(trendDomainMin([snapshot(1, 0.03)], null)).toBe(0)
    expect(trendDomainMin([], null)).toBe(0)
  })

  it('labels only the newest alert points, on opposite sides', () => {
    const point = (time: number, alert: number | null) => ({ time, dqs: 0.9, alert })
    const points = [point(1, 0.8), point(2, null), point(3, 0.7), point(4, null), point(5, 0.6)]
    expect(alertLabelPlacements([point(1, null), point(2, null)])).toEqual(new Map())
    expect(alertLabelPlacements([point(1, null), point(2, 0.8)])).toEqual(new Map([[2, 'above']]))
    expect(alertLabelPlacements(points)).toEqual(
      new Map([
        [5, 'above'],
        [3, 'below'],
      ]),
    )
    expect(alertLabelPlacements(points, 1)).toEqual(new Map([[5, 'above']]))
  })

  it('marks values below the threshold only when both exist', () => {
    expect(isBelowThreshold(0.884, 0.9)).toBe(true)
    expect(isBelowThreshold(0.9, 0.9)).toBe(false)
    expect(isBelowThreshold(0.5, null)).toBe(false)
    expect(isBelowThreshold(null, 0.9)).toBe(false)
  })
})

describe('KPI helpers', () => {
  it('explains rules without a score', () => {
    expect(scoredRulesCaption({ success: 15, failed: 3, error: 1, never_run: 1 })).toBe(
      `1 reguła z błędem, 1 nieuruchomiona`,
    )
    expect(scoredRulesCaption({ success: 1, failed: 0, error: 2, never_run: 5 })).toBe(
      `2 reguły z błędem, 5 nieuruchomionych`,
    )
    expect(scoredRulesCaption({ success: 3, failed: 1, error: 0, never_run: 0 })).toBe('')
  })

  it('splits the status bar', () => {
    expect(statusSegments({ success: 15, failed: 3, error: 1, never_run: 1 })).toEqual([
      { key: 'success', count: 15, share: 0.75 },
      { key: 'failed', count: 3, share: 0.15 },
      { key: 'error', count: 1, share: 0.05 },
      { key: 'never_run', count: 1, share: 0.05 },
    ])
    expect(statusSegments({ success: 0, failed: 0, error: 0, never_run: 0 }).every((s) => s.share === 0)).toBe(true)
  })

  it('counts active rules per dimension', () => {
    const rules = [rule(1), rule(2, { dimension: 'format' }), rule(3, { is_active: false })]
    expect(activeRulesByDimension(rules)).toEqual({ completeness: 1, uniqueness: 0, consistency: 0, format: 1 })
  })
})

describe('categoryRows', () => {
  it('sorts categories and scales bars to the largest one', () => {
    expect(categoryRows({ regex: 268, custom_sql: 9, null_check: 412 })).toEqual([
      { key: 'null_check', label: 'Braki wartości', code: 'NULL_CHECK', count: 412, share: 1 },
      { key: 'regex', label: 'Format', code: 'REGEX', count: 268, share: 268 / 412 },
      { key: 'custom_sql', label: 'Własne SQL', code: 'CUSTOM_SQL', count: 9, share: 9 / 412 },
    ])
    expect(categoryRows({})).toEqual([])
  })
})

describe('rules needing attention', () => {
  it('lists failed and error rules from the newest execution, at most five', () => {
    const rules = [
      rule(1, { last_execution: execution(11, '2026-12-14T13:00:00') }),
      rule(2, { last_execution: execution(12, '2026-12-14T14:00:00', { status: 'error' }) }),
      rule(3, { last_execution: execution(13, '2026-12-14T15:00:00', { status: 'success' }) }),
      rule(4),
      ...[5, 6, 7, 8].map((id) => rule(id, { last_execution: execution(id + 10, `2026-12-1${id - 4}T10:00:00`) })),
    ]
    expect(rulesNeedingAttention(rules).map((item) => item.id)).toEqual([2, 1, 8, 7, 6])
  })

  it('describes the reason', () => {
    expect(attentionCaption(rule(1, { last_execution: execution(1, '2026-12-14T13:00:00') }))).toBe(
      `customers.pesel · 6,30% przy progu 1,00%`,
    )
    expect(
      attentionCaption(
        rule(2, {
          target_column: 'email',
          last_execution: execution(2, '2026-12-14T13:00:00', { anomaly_ratio: 0.041, zscore: 16, is_outlier: true }),
        }),
      ),
    ).toBe(`customers.email · 4,10% przy progu 1,00% · z = 16,0`)
    expect(
      attentionCaption(
        rule(3, {
          rule_type: 'custom_sql',
          check_type: null,
          target_table: 'public.orders',
          target_column: null,
          last_execution: execution(3, '2026-12-14T13:00:00', { status: 'error', error_message: 'Przekroczono limit' }),
        }),
      ),
    ).toBe('orders · Przekroczono limit')
  })
})
