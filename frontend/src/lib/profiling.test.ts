import { describe, expect, it } from 'vitest'
import type { ProfilingResult } from '../api/types'
import {
  distributionRows,
  formatSeconds,
  isHighNullShare,
  isNewerProfile,
  latestProfile,
  latestProfiledAt,
  newRulePath,
  nullShare,
  remainingValues,
  shortTaskId,
} from './profiling'

function result(id: number, overrides: Partial<ProfilingResult> = {}): ProfilingResult {
  return {
    id,
    target_table: 'public.customers',
    target_column: 'city',
    profiled_at: '2026-12-14T13:42:00',
    row_count: 6540,
    null_count: 87,
    distinct_count: 214,
    min_value: 'Augustów',
    max_value: 'Żyrardów',
    value_distribution: [
      { value: 'Warszawa', count: 1204 },
      { value: 'Kraków', count: 688 },
      { value: 'Wrocław', count: 512 },
      { value: 'Poznań', count: 431 },
      { value: 'Gdańsk', count: 377 },
      { value: 'Łódź', count: 352 },
      { value: 'Szczecin', count: 201 },
      { value: 'Lublin', count: 188 },
      { value: 'Bydgoszcz', count: 164 },
      { value: 'Katowice', count: 159 },
    ],
    duration_ms: 1800,
    ...overrides,
  }
}

describe('latest profile', () => {
  it('picks the newest run by the server time', () => {
    const older = result(1, { profiled_at: '2026-12-14T12:00:00', duration_ms: 900 })
    const newer = result(2, { profiled_at: '2026-12-14T13:42:00.250000' })
    expect(latestProfile([newer, older])).toBe(newer)
    expect(latestProfile([])).toBeNull()
    expect(latestProfiledAt([older, newer])).toBe(Date.UTC(2026, 11, 14, 13, 42, 0, 250))
    expect(latestProfiledAt([])).toBe(0)
  })

  it('detects completion when profiled_at grows', () => {
    const before = [result(1)]
    const baseline = latestProfiledAt(before)
    expect(isNewerProfile(before, baseline)).toBe(false)
    expect(isNewerProfile([result(1), result(2, { profiled_at: '2026-12-14T13:43:00' })], baseline)).toBe(true)
    expect(isNewerProfile([result(3)], 0)).toBe(true)
  })

  it('formats the duration in seconds', () => {
    expect(formatSeconds(1800)).toBe('1,8\u00A0s')
    expect(formatSeconds(30012)).toBe('30,0\u00A0s')
  })
})

describe('column statistics', () => {
  it('marks NULL shares above 5%', () => {
    expect(nullShare(result(1, { null_count: 412 }))).toBeCloseTo(0.063, 3)
    expect(nullShare(result(1, { row_count: 0, null_count: 0 }))).toBe(0)
    expect(isHighNullShare(0.063)).toBe(true)
    expect(isHighNullShare(0.05)).toBe(false)
  })

  it('scales the distribution to the most frequent value', () => {
    const rows = distributionRows(result(1))
    expect(rows[0]).toEqual({ value: 'Warszawa', count: 1204, share: 1 })
    expect(rows[1].share).toBeCloseTo(688 / 1204, 10)
    expect(distributionRows(result(1, { value_distribution: [] }))).toEqual([])
  })

  it('counts values and records outside the top 10 as in the mockup', () => {
    // 6540 - 87 - 4276 = 2177 records; 214 - 10 = 204 values.
    expect(remainingValues(result(1))).toEqual({ values: 204, records: 2177 })
    expect(remainingValues(result(1, { distinct_count: 2, row_count: 2, null_count: 2, value_distribution: [] }))).toEqual({
      values: 2,
      records: 0,
    })
  })
})

describe('links and ids', () => {
  it('shortens the task id and builds the rule form link', () => {
    expect(shortTaskId('3f2a9c1e-7b4d-4c1a-9e2f-1234567890ab')).toBe('3f2a9c1e')
    expect(newRulePath('public.customers', 'city')).toBe('/rules?newRule=1&table=public.customers&column=city')
  })
})
