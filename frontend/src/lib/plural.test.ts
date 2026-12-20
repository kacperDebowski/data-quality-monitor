import { describe, expect, it } from 'vitest'
import { pluralPl } from './plural'

const rules = (n: number) => pluralPl(n, 'reguła', 'reguły', 'reguł')

describe('pluralPl', () => {
  it('uses the singular only for one', () => {
    expect(rules(1)).toBe('1 reguła')
  })

  it('uses the "few" form for numbers ending in 2-4', () => {
    expect(rules(2)).toBe('2 reguły')
    expect(rules(4)).toBe('4 reguły')
    expect(rules(22)).toBe('22 reguły')
    expect(rules(104)).toBe('104 reguły')
  })

  it('uses the "many" form for 0, 5-21 and numbers ending in 12-14', () => {
    expect(rules(0)).toBe('0 reguł')
    expect(rules(5)).toBe('5 reguł')
    expect(rules(12)).toBe('12 reguł')
    expect(rules(14)).toBe('14 reguł')
    expect(rules(21)).toBe('21 reguł')
    expect(rules(112)).toBe('112 reguł')
  })

  it('formats the number with grouping', () => {
    expect(pluralPl(893, 'anomalia', 'anomalie', 'anomalii')).toBe('893 anomalie')
    expect(pluralPl(1284, 'wykonanie', 'wykonania', 'wykonań')).toBe('1\u00A0284 wykonania')
  })
})
