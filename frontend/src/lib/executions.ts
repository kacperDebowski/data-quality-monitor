import type { Execution, ExecutionLogEntry, ExecutionStatus, ForeignKeyParameters, Rule } from '../api/types'
import { parseApiDate } from './dates'
import { formatInt } from './format'
import { displayTable, ruleControlCode } from './rules'
import { mean, sampleStdDev } from './stats'

// Pure helpers of the execution history (docs/FRONTEND.md 8.6).

export const EXECUTIONS_PAGE_SIZE = 10

/** Window and minimum of the backend z-score (ADR-039). */
export const BASELINE_WINDOW = 20
export const BASELINE_MINIMUM = 5

const STATUSES: ExecutionStatus[] = ['success', 'failed', 'error']
const DATE_INPUT = /^(\d{4})-(\d{2})-(\d{2})$/

// --- Filters (kept in the address: status, rule_id, from, to, page, execution) ---

export interface ExecutionFilters {
  status: ExecutionStatus | null
  ruleId: number | null
  /** Day in the browser time zone, "YYYY-MM-DD" as in <input type="date">. */
  from: string | null
  to: string | null
  page: number
  /** Execution shown in the details panel. */
  executionId: number | null
}

function positiveInt(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value)) {
    return null
  }
  const parsed = Number(value)
  return parsed > 0 && Number.isSafeInteger(parsed) ? parsed : null
}

function parseDay(value: string): Date | null {
  const match = DATE_INPUT.exec(value)
  if (!match) {
    return null
  }
  const [year, month, day] = [Number(match[1]), Number(match[2]) - 1, Number(match[3])]
  const date = new Date(year, month, day)
  // Rejects rolled-over dates such as 2026-02-31.
  return date.getFullYear() === year && date.getMonth() === month && date.getDate() === day ? date : null
}

function dayParam(value: string | null): string | null {
  return value !== null && parseDay(value) ? value : null
}

export function parseExecutionFilters(params: URLSearchParams): ExecutionFilters {
  const status = params.get('status')
  return {
    status: STATUSES.includes(status as ExecutionStatus) ? (status as ExecutionStatus) : null,
    ruleId: positiveInt(params.get('rule_id')),
    from: dayParam(params.get('from')),
    to: dayParam(params.get('to')),
    page: positiveInt(params.get('page')) ?? 1,
    executionId: positiveInt(params.get('execution')),
  }
}

/** Start of the day in the browser time zone, as UTC for the API. */
export function dayStartIso(day: string): string | undefined {
  return parseDay(day)?.toISOString()
}

/** Last millisecond of the day in the browser time zone; `to` is inclusive, so the whole day counts. */
export function dayEndIso(day: string): string | undefined {
  const date = parseDay(day)
  if (!date) {
    return undefined
  }
  date.setHours(23, 59, 59, 999)
  return date.toISOString()
}

export function dateRangeError(from: string | null, to: string | null): string | null {
  return from && to && from > to ? 'Data „Od” nie może być późniejsza niż „Do”.' : null
}

/** "1–10 z 1 284" */
export function pageRangeLabel(page: number, pageSize: number, total: number): string {
  const start = (page - 1) * pageSize + 1
  if (total === 0 || start > total) {
    return `0 z ${formatInt(total)}`
  }
  const end = Math.min(page * pageSize, total)
  return `${formatInt(start)}\u2013${formatInt(end)} z ${formatInt(total)}`
}

// --- Display ---

type TargetFields = Pick<ExecutionLogEntry, 'rule_type' | 'check_type' | 'target_table' | 'target_column'>

/**
 * Target under the rule name: "customers.email", "orders · CUSTOM_SQL", or for a foreign key
 * "orders.customer_id → customers.id" with the reference taken from the rule's parameters.
 */
export function executionTarget(entry: TargetFields, rule: Rule | null | undefined): string {
  const table = displayTable(entry.target_table)
  if (entry.rule_type === 'custom_sql') {
    return `${table} · CUSTOM_SQL`
  }
  const target = entry.target_column ? `${table}.${entry.target_column}` : table
  if (entry.check_type === 'foreign_key' && rule?.check_type === 'foreign_key') {
    const { ref_table: refTable, ref_column: refColumn } = rule.parameters as ForeignKeyParameters
    if (refTable && refColumn) {
      return `${target} \u2192 ${displayTable(refTable)}.${refColumn}`
    }
  }
  return target
}

/** "REGEX · public.customers.email" in the details panel. */
export function executionHeadline(entry: TargetFields): string {
  const target = entry.target_column ? `${entry.target_table}.${entry.target_column}` : entry.target_table
  return `${ruleControlCode(entry)} · ${target}`
}

const percentagePointFormat = new Intl.NumberFormat('pl-PL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** Standard deviation of ratios in percentage points: 0.0022 -> "0,22 pp". */
export function formatPercentagePoints(fraction: number | null | undefined): string | null {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) {
    return null
  }
  return `${percentagePointFormat.format(fraction * 100)}\u00A0pp`
}

// --- Baseline of the details panel ---

export interface BaselineStats {
  /** Anomaly ratios of the previous executions, oldest first (chart order). */
  values: number[]
  /** Null below BASELINE_MINIMUM executions, as the backend computes no z-score then. */
  mean: number | null
  stdDev: number | null
  enough: boolean
}

function isBefore(candidate: Execution, selected: Execution): boolean {
  const candidateTime = parseApiDate(candidate.execution_time).getTime()
  const selectedTime = parseApiDate(selected.execution_time).getTime()
  return candidateTime < selectedTime || (candidateTime === selectedTime && candidate.id < selected.id)
}

/**
 * Recomputes the z-score baseline of `selected` from its rule history (ADR-039): at most 20 previous
 * executions without status error and with an anomaly ratio, sample standard deviation (n - 1).
 */
export function baselineStats(history: Execution[], selected: Execution): BaselineStats {
  const previous = history
    .filter((execution) => execution.id !== selected.id && isBefore(execution, selected))
    .filter((execution) => execution.status !== 'error' && execution.anomaly_ratio !== null)
    .sort((a, b) => {
      const byTime = parseApiDate(b.execution_time).getTime() - parseApiDate(a.execution_time).getTime()
      return byTime !== 0 ? byTime : b.id - a.id
    })
    .slice(0, BASELINE_WINDOW)
  const values = previous.map((execution) => execution.anomaly_ratio as number).reverse()
  const enough = values.length >= BASELINE_MINIMUM
  return {
    values,
    mean: enough ? mean(values) : null,
    stdDev: enough ? sampleStdDev(values) : null,
    enough,
  }
}
