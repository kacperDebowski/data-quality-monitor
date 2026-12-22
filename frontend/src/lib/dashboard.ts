import type {
  Dimension,
  DqsSnapshot,
  ExecutionStatus,
  RuleListItem,
  StatusCounts,
  TrendBucket,
} from '../api/types'
import { parseApiDate } from './dates'
import { formatPercent, formatZ } from './format'
import { anomalyCategoryLabel, codeLabel } from './labels'
import { pluralPl } from './plural'
import { displayTable } from './rules'

// Pure helpers of the dashboard (docs/FRONTEND.md 8.3).

export type TrendRange = 7 | 30 | 90

export const TREND_RANGES: TrendRange[] = [7, 30, 90]
export const DEFAULT_TREND_RANGE: TrendRange = 30

const HOUR_MS = 60 * 60 * 1000
const DAY_MS = 24 * HOUR_MS

export function parseTrendRange(value: string | null): TrendRange {
  const parsed = Number(value)
  return TREND_RANGES.includes(parsed as TrendRange) ? (parsed as TrendRange) : DEFAULT_TREND_RANGE
}

/**
 * Query of the trend chart. Buckets are UTC hours or days (B2); `from` is aligned to a bucket start,
 * so 7 days give at most 168 hourly points and 30 or 90 days at most 30 or 90 daily points.
 */
export function trendQuery(range: TrendRange, now: Date): { from: string; bucket: TrendBucket } {
  const start = new Date(now.getTime())
  if (range === 7) {
    start.setUTCMinutes(0, 0, 0)
    return { from: new Date(start.getTime() - (range * 24 - 1) * HOUR_MS).toISOString(), bucket: 'hour' }
  }
  start.setUTCHours(0, 0, 0, 0)
  return { from: new Date(start.getTime() - (range - 1) * DAY_MS).toISOString(), bucket: 'day' }
}

// --- Trend points and threshold crossings ---

export interface TrendPoint {
  /** Milliseconds since the epoch, for a time axis. */
  time: number
  dqs: number
  /** Lowest DQS of the bucket where the value fell below the threshold; null elsewhere. */
  alert: number | null
}

function lowest(snapshot: DqsSnapshot): number {
  return snapshot.dqs_min === null ? snapshot.dqs : Math.min(snapshot.dqs, snapshot.dqs_min)
}

/**
 * Marks the buckets where DQS fell below the threshold after being at or above it (ADR-039). The bucket
 * minimum counts, so a dip in the middle of a day is not hidden by a recovery before its end. The first
 * point is never marked: the value before the range is unknown.
 */
export function trendPoints(snapshots: DqsSnapshot[], threshold: number | null): TrendPoint[] {
  return snapshots.map((snapshot, index) => {
    const previous = index > 0 ? snapshots[index - 1] : null
    const low = lowest(snapshot)
    const crossed = threshold !== null && previous !== null && previous.dqs >= threshold && low < threshold
    return { time: parseApiDate(snapshot.computed_at).getTime(), dqs: snapshot.dqs, alert: crossed ? low : null }
  })
}

export type AlertLabelPlacement = 'above' | 'below'

/**
 * Newest alert points that get a permanent label, by time: the newest above its point, the one before
 * it below, so two close points do not cover each other's labels. Older points keep only the marker
 * and the tooltip (ADR-042).
 */
export function alertLabelPlacements(points: TrendPoint[], max = 2): Map<number, AlertLabelPlacement> {
  const newestFirst = points.filter((point) => point.alert !== null).reverse().slice(0, max)
  return new Map(newestFirst.map((point, index) => [point.time, index % 2 === 0 ? 'above' : 'below']))
}

/** Lower bound of the Y axis: the multiple of 5 pp below the data and the threshold, at least 0. */
export function trendDomainMin(snapshots: DqsSnapshot[], threshold: number | null): number {
  const values = snapshots.map(lowest)
  if (threshold !== null) {
    values.push(threshold)
  }
  if (values.length === 0) {
    return 0
  }
  // Rounding first keeps 0.29 * 100 = 28.999... from dropping a whole step.
  const percent = Math.round(Math.min(...values) * 100 * 1e6) / 1e6
  return Math.max(0, (Math.floor(percent / 5) * 5) / 100)
}

/** Orange marking applies only when both the value and the source threshold exist. */
export function isBelowThreshold(value: number | null | undefined, threshold: number | null | undefined): boolean {
  return value !== null && value !== undefined && threshold !== null && threshold !== undefined && value < threshold
}

// --- KPI cards ---

/** "1 reguła z błędem, 1 nieuruchomiona": why rules have no score. */
export function scoredRulesCaption(counts: StatusCounts): string {
  const parts: string[] = []
  if (counts.error > 0) {
    parts.push(pluralPl(counts.error, 'reguła z błędem', 'reguły z błędem', 'reguł z błędem'))
  }
  if (counts.never_run > 0) {
    parts.push(pluralPl(counts.never_run, 'nieuruchomiona', 'nieuruchomione', 'nieuruchomionych'))
  }
  return parts.join(', ')
}

export type StatusSegmentKey = ExecutionStatus | 'never_run'

export interface StatusSegment {
  key: StatusSegmentKey
  count: number
  /** Fraction of all active rules, 0 when there are none. */
  share: number
}

const SEGMENT_ORDER: StatusSegmentKey[] = ['success', 'failed', 'error', 'never_run']

export function statusSegments(counts: StatusCounts): StatusSegment[] {
  const total = SEGMENT_ORDER.reduce((sum, key) => sum + counts[key], 0)
  return SEGMENT_ORDER.map((key) => ({ key, count: counts[key], share: total > 0 ? counts[key] / total : 0 }))
}

export function activeRulesByDimension(rules: RuleListItem[]): Record<Dimension, number> {
  const counts: Record<Dimension, number> = { completeness: 0, uniqueness: 0, consistency: 0, format: 0 }
  for (const rule of rules) {
    if (rule.is_active) {
      counts[rule.dimension] += 1
    }
  }
  return counts
}

// --- Error categories ---

export interface CategoryRow {
  key: string
  label: string
  code: string
  count: number
  /** Relative to the largest category, for the bar. */
  share: number
}

export function categoryRows(anomalies: Record<string, number>): CategoryRow[] {
  const entries = Object.entries(anomalies).sort(([keyA, a], [keyB, b]) => b - a || keyA.localeCompare(keyB))
  const max = entries.length > 0 ? entries[0][1] : 0
  return entries.map(([key, count]) => ({
    key,
    label: anomalyCategoryLabel(key),
    code: codeLabel(key),
    count,
    share: max > 0 ? count / max : 0,
  }))
}

// --- Rules needing attention ---

export function rulesNeedingAttention(rules: RuleListItem[], limit = 5): RuleListItem[] {
  return rules
    .filter((rule) => rule.last_execution?.status === 'failed' || rule.last_execution?.status === 'error')
    .sort((a, b) => {
      // Both have a last execution after the filter above.
      const timeA = parseApiDate(a.last_execution!.execution_time).getTime()
      const timeB = parseApiDate(b.last_execution!.execution_time).getTime()
      return timeB - timeA || b.last_execution!.id - a.last_execution!.id
    })
    .slice(0, limit)
}

/** "customers.pesel · 6,30% przy progu 1,00% · z = 16,0" or "orders · <error message>". */
export function attentionCaption(rule: RuleListItem): string {
  const table = displayTable(rule.target_table)
  const target = rule.target_column ? `${table}.${rule.target_column}` : table
  const execution = rule.last_execution
  if (!execution) {
    return target
  }
  if (execution.status === 'error') {
    return execution.error_message ? `${target} · ${execution.error_message}` : target
  }
  const caption = `${target} · ${formatPercent(execution.anomaly_ratio, 2)} przy progu ${formatPercent(rule.max_anomaly_ratio, 2)}`
  return execution.is_outlier ? `${caption} · z = ${formatZ(execution.zscore)}` : caption
}
