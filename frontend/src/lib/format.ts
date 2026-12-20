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

export type PercentInputResult = { ok: true; value: number | null } | { ok: false; error: string }

/**
 * Form field in percent (0-100) to the API fraction (0-1); an empty field means null (e.g. alert off).
 * Accepts a decimal comma, since users type Polish numbers.
 */
export function percentInputToFraction(text: string): PercentInputResult {
  const normalized = text.trim().replace(',', '.')
  if (normalized === '') {
    return { ok: true, value: null }
  }
  const percent = Number(normalized)
  if (!Number.isFinite(percent)) {
    return { ok: false, error: 'Podaj liczbę od 0 do 100.' }
  }
  if (percent < 0 || percent > 100) {
    return { ok: false, error: 'Wartość musi mieścić się w zakresie od 0 do 100.' }
  }
  return { ok: true, value: Number((percent / 100).toFixed(6)) }
}

/** API fraction to a form field value in percent; rounding hides binary noise (0.9 * 100 = 90.00000000000001). */
export function fractionToPercentInput(fraction: number | null | undefined): string {
  if (isMissing(fraction)) {
    return ''
  }
  return String(Number((fraction * 100).toFixed(4)))
}
