import { describe, expect, it } from 'vitest'
import { anomalyCategoryLabel, codeLabel } from './labels'

describe('codeLabel', () => {
  it('shows API enumeration values in upper case', () => {
    expect(codeLabel('null_check')).toBe('NULL_CHECK')
    expect(codeLabel('scheduled')).toBe('SCHEDULED')
  })
})

describe('anomalyCategoryLabel', () => {
  it('labels check types and custom SQL', () => {
    expect(anomalyCategoryLabel('null_check')).toBe('Braki wartości')
    expect(anomalyCategoryLabel('custom_sql')).toBe('Własne SQL')
  })

  it('falls back to the code for an unknown category', () => {
    expect(anomalyCategoryLabel('new_check')).toBe('NEW_CHECK')
  })
})
