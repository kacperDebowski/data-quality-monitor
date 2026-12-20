export function mean(values: number[]): number | null {
  if (values.length === 0) {
    return null
  }
  return values.reduce((sum, value) => sum + value, 0) / values.length
}

/** Sample standard deviation (n - 1), the same estimator as the backend z-score (ADR-039). */
export function sampleStdDev(values: number[]): number | null {
  const average = mean(values)
  if (average === null || values.length < 2) {
    return null
  }
  const squaredDeviations = values.reduce((sum, value) => sum + (value - average) ** 2, 0)
  return Math.sqrt(squaredDeviations / (values.length - 1))
}
