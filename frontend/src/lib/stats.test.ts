import { describe, expect, it } from 'vitest'
import { mean, sampleStdDev } from './stats'

describe('mean', () => {
  it('averages the values', () => {
    expect(mean([1, 2, 3, 4])).toBe(2.5)
  })

  it('returns null for an empty list', () => {
    expect(mean([])).toBeNull()
  })
})

describe('sampleStdDev', () => {
  it('divides by n - 1', () => {
    // Deviations from the mean 5: squares sum to 32; 32 / 7 under the root.
    expect(sampleStdDev([2, 4, 4, 4, 5, 5, 7, 9])).toBeCloseTo(Math.sqrt(32 / 7), 12)
  })

  it('is zero for a constant history', () => {
    expect(sampleStdDev([0.01, 0.01, 0.01, 0.01, 0.01])).toBe(0)
  })

  it('returns null for fewer than two values', () => {
    expect(sampleStdDev([0.5])).toBeNull()
    expect(sampleStdDev([])).toBeNull()
  })
})
