import type {
  CheckType,
  Dimension,
  Execution,
  Rule,
  RuleCreate,
  RuleParameters,
  RuleType,
  RuleUpdate,
} from '../api/types'
import { formatInt, formatPercent, fractionToPercentInput, percentInputToFraction } from './format'
import { codeLabel } from './labels'

// Pure helpers of the rule catalog: form payloads, filters and display formats (docs/FRONTEND.md 8.5).

export type FormResult<T> = { ok: true; payload: T } | { ok: false; error: string }

/** Mirrors the backend defaults (ADR-009): the dimension a built-in check gets when none is chosen. */
export const DEFAULT_DIMENSION_BY_CHECK_TYPE: Record<CheckType, Dimension> = {
  null_check: 'completeness',
  duplicate: 'uniqueness',
  regex: 'format',
  range: 'format',
  foreign_key: 'consistency',
}

export const DIMENSIONS: Dimension[] = ['completeness', 'uniqueness', 'consistency', 'format']
export const CHECK_TYPES: CheckType[] = ['null_check', 'duplicate', 'regex', 'range', 'foreign_key']

const NAME_MAX_LENGTH = 100

// --- Form values ---

export interface RuleFormValues {
  name: string
  ruleType: RuleType
  checkType: CheckType
  /** Schema-qualified name from the source schema (qualified_name). */
  table: string
  column: string
  pattern: string
  rangeMin: string
  rangeMax: string
  refTable: string
  refColumn: string
  customSql: string
  totalSql: string
  /** Empty means the default of the check type (built-in rules only). */
  dimension: Dimension | ''
  /** Percent, 0-100. */
  threshold: string
  weight: string
  /** Minutes; empty means manual runs only. */
  interval: string
  isActive: boolean
}

export const EMPTY_RULE_FORM: RuleFormValues = {
  name: '',
  ruleType: 'built_in',
  checkType: 'null_check',
  table: '',
  column: '',
  pattern: '',
  rangeMin: '',
  rangeMax: '',
  refTable: '',
  refColumn: '',
  customSql: '',
  totalSql: '',
  dimension: '',
  threshold: '0',
  weight: '1',
  interval: '',
  isActive: true,
}

export interface RuleEditValues {
  name: string
  description: string
  dimension: Dimension
  threshold: string
  weight: string
  interval: string
  isActive: boolean
}

// --- Field parsing (Polish messages, decimal comma accepted) ---

type FieldResult<T> = { ok: true; value: T } | { ok: false; error: string }

function parseDecimal(text: string): number | null {
  const normalized = text.trim().replace(',', '.')
  if (normalized === '') {
    return null
  }
  const value = Number(normalized)
  return Number.isFinite(value) ? value : NaN
}

function parseName(text: string): FieldResult<string> {
  const name = text.trim()
  if (!name) {
    return { ok: false, error: 'Podaj nazwę reguły.' }
  }
  if (name.length > NAME_MAX_LENGTH) {
    return { ok: false, error: `Nazwa może mieć najwyżej ${NAME_MAX_LENGTH} znaków.` }
  }
  return { ok: true, value: name }
}

/** Empty threshold means 0, the API default (every anomaly fails the rule). */
function parseThreshold(text: string): FieldResult<number> {
  const parsed = percentInputToFraction(text)
  if (!parsed.ok) {
    return { ok: false, error: `Próg (%): ${parsed.error}` }
  }
  return { ok: true, value: parsed.value ?? 0 }
}

function parseWeight(text: string): FieldResult<number> {
  const value = parseDecimal(text)
  if (value === null) {
    return { ok: true, value: 1 }
  }
  if (Number.isNaN(value) || value <= 0) {
    return { ok: false, error: 'Waga: podaj liczbę większą od 0.' }
  }
  return { ok: true, value }
}

function parseInterval(text: string): FieldResult<number | null> {
  const value = parseDecimal(text)
  if (value === null) {
    return { ok: true, value: null }
  }
  if (!Number.isInteger(value) || value <= 0) {
    return { ok: false, error: 'Co ile min: podaj liczbę całkowitą większą od 0 albo zostaw puste pole.' }
  }
  return { ok: true, value }
}

function parseParameters(values: RuleFormValues): FieldResult<RuleParameters> {
  switch (values.checkType) {
    case 'regex': {
      const pattern = values.pattern.trim()
      return pattern ? { ok: true, value: { pattern } } : { ok: false, error: 'Podaj wzorzec wyrażenia regularnego.' }
    }
    case 'range': {
      const min = parseDecimal(values.rangeMin)
      const max = parseDecimal(values.rangeMax)
      if (Number.isNaN(min) || Number.isNaN(max)) {
        return { ok: false, error: 'Minimum i maksimum muszą być liczbami.' }
      }
      if (min === null && max === null) {
        return { ok: false, error: 'Podaj co najmniej jedną granicę zakresu (minimum lub maksimum).' }
      }
      if (min !== null && max !== null && min > max) {
        return { ok: false, error: 'Minimum nie może być większe od maksimum.' }
      }
      return {
        ok: true,
        value: { ...(min !== null ? { min } : {}), ...(max !== null ? { max } : {}) },
      }
    }
    case 'foreign_key':
      return values.refTable && values.refColumn
        ? { ok: true, value: { ref_table: values.refTable, ref_column: values.refColumn } }
        : { ok: false, error: 'Wybierz tabelę i kolumnę referencyjną.' }
    default:
      return { ok: true, value: {} }
  }
}

// --- Payloads ---

export function buildRuleCreatePayload(values: RuleFormValues, databaseId: number): FormResult<RuleCreate> {
  const name = parseName(values.name)
  if (!name.ok) {
    return { ok: false, error: name.error }
  }
  if (!values.table) {
    return { ok: false, error: 'Wybierz tabelę.' }
  }
  const threshold = parseThreshold(values.threshold)
  if (!threshold.ok) {
    return { ok: false, error: threshold.error }
  }
  const weight = parseWeight(values.weight)
  if (!weight.ok) {
    return { ok: false, error: weight.error }
  }
  const interval = parseInterval(values.interval)
  if (!interval.ok) {
    return { ok: false, error: interval.error }
  }
  const settings = {
    database_id: databaseId,
    name: name.value,
    target_table: values.table,
    max_anomaly_ratio: threshold.value,
    weight: weight.value,
    interval_minutes: interval.value,
    is_active: values.isActive,
  }

  if (values.ruleType === 'custom_sql') {
    const customSql = values.customSql.trim()
    if (!customSql) {
      return { ok: false, error: 'Podaj zapytanie zliczające anomalie.' }
    }
    if (!values.dimension) {
      return { ok: false, error: 'Wybierz wymiar jakości (wymagany dla własnego SQL).' }
    }
    const totalSql = values.totalSql.trim()
    return {
      ok: true,
      payload: {
        ...settings,
        rule_type: 'custom_sql',
        custom_sql: customSql,
        total_sql: totalSql || null,
        dimension: values.dimension,
      },
    }
  }

  if (!values.column) {
    return { ok: false, error: 'Wybierz kolumnę.' }
  }
  const parameters = parseParameters(values)
  if (!parameters.ok) {
    return { ok: false, error: parameters.error }
  }
  return {
    ok: true,
    payload: {
      ...settings,
      rule_type: 'built_in',
      check_type: values.checkType,
      target_column: values.column,
      parameters: parameters.value,
      // Omitted dimension lets the API apply the default of the check type.
      ...(values.dimension ? { dimension: values.dimension } : {}),
    },
  }
}

export function ruleToEditValues(rule: Rule): RuleEditValues {
  return {
    name: rule.name,
    description: rule.description ?? '',
    dimension: rule.dimension,
    threshold: fractionToPercentInput(rule.max_anomaly_ratio),
    weight: String(rule.weight),
    interval: rule.interval_minutes === null ? '' : String(rule.interval_minutes),
    isActive: rule.is_active,
  }
}

/** PATCH body with only the fields that differ from the rule; an empty object means no changes. */
export function buildRuleUpdatePayload(values: RuleEditValues, rule: Rule): FormResult<RuleUpdate> {
  const name = parseName(values.name)
  if (!name.ok) {
    return { ok: false, error: name.error }
  }
  const threshold = parseThreshold(values.threshold)
  if (!threshold.ok) {
    return { ok: false, error: threshold.error }
  }
  const weight = parseWeight(values.weight)
  if (!weight.ok) {
    return { ok: false, error: weight.error }
  }
  const interval = parseInterval(values.interval)
  if (!interval.ok) {
    return { ok: false, error: interval.error }
  }
  const description = values.description.trim() || null

  const changes: RuleUpdate = {}
  if (name.value !== rule.name) {
    changes.name = name.value
  }
  if (description !== (rule.description || null)) {
    changes.description = description
  }
  if (values.dimension !== rule.dimension) {
    changes.dimension = values.dimension
  }
  if (threshold.value !== rule.max_anomaly_ratio) {
    changes.max_anomaly_ratio = threshold.value
  }
  if (weight.value !== rule.weight) {
    changes.weight = weight.value
  }
  if (interval.value !== rule.interval_minutes) {
    changes.interval_minutes = interval.value
  }
  if (values.isActive !== rule.is_active) {
    changes.is_active = values.isActive
  }
  return { ok: true, payload: changes }
}

// --- Filters (kept in the address: table, dimension, active) ---

export type ActivityFilter = 'active' | 'inactive' | 'all'

export interface RuleFilters {
  table: string | null
  dimension: Dimension | null
  activity: ActivityFilter
}

export function parseRuleFilters(params: URLSearchParams): RuleFilters {
  const dimension = params.get('dimension')
  const activity = params.get('active')
  return {
    table: params.get('table') || null,
    dimension: DIMENSIONS.includes(dimension as Dimension) ? (dimension as Dimension) : null,
    activity: activity === 'inactive' || activity === 'all' ? activity : 'active',
  }
}

export function filterRules<T extends Rule>(rules: T[], filters: RuleFilters): T[] {
  return rules.filter(
    (rule) =>
      (filters.table === null || rule.target_table === filters.table) &&
      (filters.dimension === null || rule.dimension === filters.dimension) &&
      (filters.activity === 'all' || rule.is_active === (filters.activity === 'active')),
  )
}

export function ruleTables(rules: Rule[]): string[] {
  return [...new Set(rules.map((rule) => rule.target_table))].sort((a, b) => a.localeCompare(b))
}

// --- Display ---

const weightFormat = new Intl.NumberFormat('pl-PL', { minimumFractionDigits: 1, maximumFractionDigits: 2 })

/** The public schema is implied; other schemas stay visible. */
export function displayTable(qualifiedName: string): string {
  return qualifiedName.startsWith('public.') ? qualifiedName.slice('public.'.length) : qualifiedName
}

export function formatSchedule(intervalMinutes: number | null): string {
  return intervalMinutes === null ? 'tylko ręcznie' : `co ${formatInt(intervalMinutes)} min`
}

/** "1,00% · 2,0" */
export function formatThresholdWeight(maxAnomalyRatio: number, weight: number): string {
  return `${formatPercent(maxAnomalyRatio, 2)} · ${weightFormat.format(weight)}`
}

/** Code of the check shown in monospace: NULL_CHECK ... or CUSTOM_SQL. */
export function ruleControlCode(rule: Pick<Rule, 'rule_type' | 'check_type'>): string {
  return codeLabel(rule.check_type ?? rule.rule_type)
}

/** Tooltip of the last result: the error, or the ratio with anomalies per scanned rows. */
export function lastResultTitle(execution: Execution | null): string | undefined {
  if (!execution) {
    return undefined
  }
  if (execution.status === 'error') {
    return execution.error_message ?? undefined
  }
  return `Odsetek anomalii ${formatPercent(execution.anomaly_ratio, 2)} · ${formatInt(execution.anomaly_count)} / ${formatInt(execution.rows_scanned)}`
}
