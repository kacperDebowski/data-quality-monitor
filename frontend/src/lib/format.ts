// Number formats of the interface (pl-PL). Ratios from the API are fractions from 0 to 1.

export const EMPTY_VALUE = '—'

const MINUS_SIGN = '\u2212'

const intFormat = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 0, useGrouping: 'always' })

const percentFormats = new Map<number, Intl.NumberFormat>()

function percentFormat(digits: number): Intl.NumberFormat {
  let format = percentFormats.get(digits)
  if (!format) {
    format = new Intl.NumberFormat('pl-PL', {
      style: 'percent',
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    })
    percentFormats.set(digits, format)
  }
  return format
}

const zFormatSmall = new Intl.NumberFormat('pl-PL', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  useGrouping: 'always',
})

const zFormatLarge = new Intl.NumberFormat('pl-PL', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  useGrouping: 'always',
})

function isMissing(value: number | null | undefined): value is null | undefined {
  return value === null || value === undefined || Number.isNaN(value)
}

/** DQS and aggregated scores use 1 digit, thresholds and anomaly ratios 2 digits ("93,8%", "1,00%"). */
export function formatPercent(fraction: number | null | undefined, digits = 1): string {
  return isMissing(fraction) ? EMPTY_VALUE : percentFormat(digits).format(fraction)
}

/** Groups thousands also for four-digit numbers ("6 540"), which pl-PL does not do by default. */
export function formatInt(value: number | null | undefined): string {
  return isMissing(value) ? EMPTY_VALUE : intFormat.format(value)
}

/**
 * z-score with a typographic minus, as in the mockups: two digits below 10 ("−0,40", "1,12"),
 * one digit from 10 up ("16,0"), where the extra precision carries no information.
 */
export function formatZ(z: number | null | undefined): string {
  if (isMissing(z)) {
    return EMPTY_VALUE
  }
  const magnitude = Math.abs(z)
  const formatted = magnitude >= 10 ? zFormatLarge.format(magnitude) : zFormatSmall.format(magnitude)
  return z < 0 && /[1-9]/.test(formatted) ? `${MINUS_SIGN}${formatted}` : formatted
}

export function formatDuration(ms: number | null | undefined): string {
  return isMissing(ms) ? EMPTY_VALUE : `${formatInt(ms)} ms`
}
