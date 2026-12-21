import { describe, expect, it } from 'vitest'
import type { Execution, Rule } from '../api/types'
import {
  EMPTY_RULE_FORM,
  buildRuleCreatePayload,
  buildRuleUpdatePayload,
  displayTable,
  filterRules,
  formatSchedule,
  formatThresholdWeight,
  lastResultTitle,
  parseRuleFilters,
  ruleControlCode,
  ruleTables,
  ruleToEditValues,
  type RuleFormValues,
} from './rules'

const NBSP = '\u00A0'

function rule(overrides: Partial<Rule> = {}): Rule {
  return {
    id: 1,
    database_id: 7,
    name: 'Email nie jest pusty',
    description: null,
    rule_type: 'built_in',
    check_type: 'null_check',
    target_table: 'public.customers',
    target_column: 'email',
    parameters: {},
    custom_sql: null,
    total_sql: null,
    max_anomaly_ratio: 0.01,
    weight: 2,
    interval_minutes: 15,
    is_active: true,
    dimension: 'completeness',
    next_run_at: null,
    created_at: '2026-12-01T10:00:00',
    ...overrides,
  }
}

function form(overrides: Partial<RuleFormValues> = {}): RuleFormValues {
  return {
    ...EMPTY_RULE_FORM,
    name: 'Reguła',
    table: 'public.customers',
    column: 'email',
    ...overrides,
  }
}

describe('buildRuleCreatePayload', () => {
  it('builds a built-in rule and omits the dimension left at its default', () => {
    expect(buildRuleCreatePayload(form({ name: '  Email  ', threshold: '1,5', weight: '', interval: '15' }), 7)).toEqual({
      ok: true,
      payload: {
        database_id: 7,
        name: 'Email',
        target_table: 'public.customers',
        max_anomaly_ratio: 0.015,
        weight: 1,
        interval_minutes: 15,
        is_active: true,
        rule_type: 'built_in',
        check_type: 'null_check',
        target_column: 'email',
        parameters: {},
      },
    })
  })

  it('sends a chosen dimension and treats an empty threshold as 0', () => {
    const result = buildRuleCreatePayload(form({ dimension: 'consistency', threshold: '' }), 7)
    expect(result.ok && result.payload).toMatchObject({ dimension: 'consistency', max_anomaly_ratio: 0 })
  })

  it('requires a name, a table and a column', () => {
    expect(buildRuleCreatePayload(form({ name: '   ' }), 7)).toEqual({ ok: false, error: 'Podaj nazwę reguły.' })
    expect(buildRuleCreatePayload(form({ name: 'x'.repeat(101) }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ table: '' }), 7)).toEqual({ ok: false, error: 'Wybierz tabelę.' })
    expect(buildRuleCreatePayload(form({ column: '' }), 7)).toEqual({ ok: false, error: 'Wybierz kolumnę.' })
  })

  it('validates threshold, weight and interval', () => {
    expect(buildRuleCreatePayload(form({ threshold: '120' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ weight: '0' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ weight: 'abc' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ interval: '1,5' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ interval: '-5' }), 7).ok).toBe(false)
    const result = buildRuleCreatePayload(form({ weight: '2,5', interval: '' }), 7)
    expect(result.ok && result.payload).toMatchObject({ weight: 2.5, interval_minutes: null })
  })

  it('requires a regex pattern', () => {
    expect(buildRuleCreatePayload(form({ checkType: 'regex', pattern: ' ' }), 7).ok).toBe(false)
    const result = buildRuleCreatePayload(form({ checkType: 'regex', pattern: '^[a-z]+$' }), 7)
    expect(result.ok && result.payload).toMatchObject({ parameters: { pattern: '^[a-z]+$' } })
  })

  it('accepts a one-sided range with a decimal comma and rejects min above max', () => {
    const result = buildRuleCreatePayload(form({ checkType: 'range', rangeMin: '0,5', rangeMax: '' }), 7)
    expect(result.ok && result.payload).toMatchObject({ parameters: { min: 0.5 } })
    expect(buildRuleCreatePayload(form({ checkType: 'range' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ checkType: 'range', rangeMin: '10', rangeMax: '1' }), 7)).toEqual({
      ok: false,
      error: 'Minimum nie może być większe od maksimum.',
    })
    expect(buildRuleCreatePayload(form({ checkType: 'range', rangeMin: 'x' }), 7).ok).toBe(false)
  })

  it('requires both foreign key references', () => {
    expect(buildRuleCreatePayload(form({ checkType: 'foreign_key', refTable: 'public.orders' }), 7).ok).toBe(false)
    const result = buildRuleCreatePayload(
      form({ checkType: 'foreign_key', refTable: 'public.orders', refColumn: 'id' }),
      7,
    )
    expect(result.ok && result.payload).toMatchObject({
      parameters: { ref_table: 'public.orders', ref_column: 'id' },
    })
  })

  it('builds a custom SQL rule without a column, check type or parameters', () => {
    const values = form({ ruleType: 'custom_sql', customSql: ' SELECT 1 ', totalSql: ' ', dimension: 'format' })
    const result = buildRuleCreatePayload(values, 7)
    expect(result).toEqual({
      ok: true,
      payload: {
        database_id: 7,
        name: 'Reguła',
        target_table: 'public.customers',
        max_anomaly_ratio: 0,
        weight: 1,
        interval_minutes: null,
        is_active: true,
        rule_type: 'custom_sql',
        custom_sql: 'SELECT 1',
        total_sql: null,
        dimension: 'format',
      },
    })
  })

  it('requires the query and the dimension of a custom SQL rule', () => {
    expect(buildRuleCreatePayload(form({ ruleType: 'custom_sql', dimension: 'format' }), 7).ok).toBe(false)
    expect(buildRuleCreatePayload(form({ ruleType: 'custom_sql', customSql: 'SELECT 1' }), 7).ok).toBe(false)
  })
})

describe('buildRuleUpdatePayload', () => {
  it('returns no changes for untouched values', () => {
    const original = rule({ max_anomaly_ratio: 0.009 })
    expect(buildRuleUpdatePayload(ruleToEditValues(original), original)).toEqual({ ok: true, payload: {} })
  })

  it('returns only the changed fields', () => {
    const original = rule()
    const values = {
      ...ruleToEditValues(original),
      name: ' Nowa ',
      description: 'Opis',
      threshold: '5',
      interval: '',
      isActive: false,
    }
    expect(buildRuleUpdatePayload(values, original)).toEqual({
      ok: true,
      payload: {
        name: 'Nowa',
        description: 'Opis',
        max_anomaly_ratio: 0.05,
        interval_minutes: null,
        is_active: false,
      },
    })
  })

  it('clears the description with null and reports invalid values', () => {
    const original = rule({ description: 'Stary opis' })
    expect(buildRuleUpdatePayload({ ...ruleToEditValues(original), description: ' ' }, original)).toEqual({
      ok: true,
      payload: { description: null },
    })
    expect(buildRuleUpdatePayload({ ...ruleToEditValues(original), weight: '-1' }, original).ok).toBe(false)
  })
})

describe('rule filters', () => {
  const rules = [
    rule({ id: 1 }),
    rule({ id: 2, target_table: 'public.orders', dimension: 'format' }),
    rule({ id: 3, is_active: false }),
  ]

  it('parses the address with the active rules as default', () => {
    expect(parseRuleFilters(new URLSearchParams())).toEqual({ table: null, dimension: null, activity: 'active' })
    expect(parseRuleFilters(new URLSearchParams('table=public.orders&dimension=format&active=all'))).toEqual({
      table: 'public.orders',
      dimension: 'format',
      activity: 'all',
    })
    expect(parseRuleFilters(new URLSearchParams('dimension=bad&active=bad'))).toEqual({
      table: null,
      dimension: null,
      activity: 'active',
    })
  })

  it('filters by table, dimension and activity', () => {
    const ids = (filtered: Rule[]) => filtered.map((item) => item.id)
    expect(ids(filterRules(rules, { table: null, dimension: null, activity: 'active' }))).toEqual([1, 2])
    expect(ids(filterRules(rules, { table: null, dimension: null, activity: 'inactive' }))).toEqual([3])
    expect(ids(filterRules(rules, { table: 'public.customers', dimension: null, activity: 'all' }))).toEqual([1, 3])
    expect(ids(filterRules(rules, { table: null, dimension: 'format', activity: 'all' }))).toEqual([2])
  })

  it('lists unique tables in order', () => {
    expect(ruleTables(rules)).toEqual(['public.customers', 'public.orders'])
  })
})

describe('rule display', () => {
  it('hides only the public schema', () => {
    expect(displayTable('public.customers')).toBe('customers')
    expect(displayTable('sales.orders')).toBe('sales.orders')
  })

  it('formats the schedule, threshold and weight', () => {
    expect(formatSchedule(15)).toBe('co 15 min')
    expect(formatSchedule(1440)).toBe(`co 1${NBSP}440 min`)
    expect(formatSchedule(null)).toBe('tylko ręcznie')
    expect(formatThresholdWeight(0.01, 2)).toBe(`1,00% · 2,0`)
    expect(formatThresholdWeight(0, 1.25)).toBe(`0,00% · 1,25`)
  })

  it('shows the check code or CUSTOM_SQL', () => {
    expect(ruleControlCode(rule())).toBe('NULL_CHECK')
    expect(ruleControlCode(rule({ rule_type: 'custom_sql', check_type: null }))).toBe('CUSTOM_SQL')
  })

  it('describes the last result', () => {
    const execution: Execution = {
      id: 5,
      rule_id: 1,
      execution_time: '2026-12-14T13:02:00',
      status: 'failed',
      trigger: 'manual',
      anomaly_count: 12,
      rows_scanned: 1000,
      duration_ms: 40,
      anomaly_ratio: 0.012,
      zscore: null,
      is_outlier: false,
      error_message: null,
    }
    expect(lastResultTitle(null)).toBeUndefined()
    expect(lastResultTitle(execution)).toBe(`Odsetek anomalii 1,20% · 12 / 1${NBSP}000`)
    expect(lastResultTitle({ ...execution, status: 'error', error_message: 'Brak tabeli' })).toBe('Brak tabeli')
  })
})
