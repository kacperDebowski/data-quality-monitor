import type { ApiDateTime, ProfilingResult } from '../api/types'
import { parseApiDate } from './dates'

// Pure helpers of the profiling screen (docs/FRONTEND.md 8.7, ADR-038).

/** NULL share above which the value is marked orange. */
export const HIGH_NULL_SHARE = 0.05

const TASK_ID_PREFIX = 8

function time(value: ApiDateTime): number {
  return parseApiDate(value).getTime()
}

/** The newest run among the results: the time and duration for "Ostatni profil". */
export function latestProfile(results: ProfilingResult[]): ProfilingResult | null {
  return results.reduce<ProfilingResult | null>(
    (latest, result) => (latest === null || time(result.profiled_at) > time(latest.profiled_at) ? result : latest),
    null,
  )
}

/** Largest profiled_at in milliseconds; 0 when nothing was profiled yet. */
export function latestProfiledAt(results: ProfilingResult[]): number {
  const latest = latestProfile(results)
  return latest ? time(latest.profiled_at) : 0
}

/**
 * Completion check of a queued run: the server's profiled_at grows past the value read before the
 * request, so the client clock never takes part (ADR-038: the API has no task status).
 */
export function isNewerProfile(results: ProfilingResult[], baseline: number): boolean {
  return latestProfiledAt(results) > baseline
}

const secondsFormat = new Intl.NumberFormat('pl-PL', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

/** "1,8 s" */
export function formatSeconds(ms: number): string {
  return `${secondsFormat.format(ms / 1000)}\u00A0s`
}

export function nullShare(result: ProfilingResult): number {
  return result.row_count > 0 ? result.null_count / result.row_count : 0
}

export function isHighNullShare(share: number): boolean {
  return share > HIGH_NULL_SHARE
}

export interface DistributionRow {
  value: string
  count: number
  /** Relative to the most frequent value, for the bar. */
  share: number
}

export function distributionRows(result: ProfilingResult): DistributionRow[] {
  const max = result.value_distribution.reduce((highest, item) => Math.max(highest, item.count), 0)
  return result.value_distribution.map((item) => ({
    value: item.value,
    count: item.count,
    share: max > 0 ? item.count / max : 0,
  }))
}

/**
 * Values outside the top 10: how many distinct values and how many non-NULL records they hold
 * ("Pozostałe 204 wartości: 2 177").
 */
export function remainingValues(result: ProfilingResult): { values: number; records: number } {
  const shownRecords = result.value_distribution.reduce((sum, item) => sum + item.count, 0)
  return {
    values: Math.max(0, result.distinct_count - result.value_distribution.length),
    records: Math.max(0, result.row_count - result.null_count - shownRecords),
  }
}

export function shortTaskId(taskId: string): string {
  return taskId.slice(0, TASK_ID_PREFIX)
}

/** Opens the rule form prefilled with the column (docs/FRONTEND.md 8.5). */
export function newRulePath(table: string, column: string): string {
  return `/rules?${new URLSearchParams({ newRule: '1', table, column }).toString()}`
}
