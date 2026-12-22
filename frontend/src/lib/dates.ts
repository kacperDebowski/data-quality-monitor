import type { ApiDateTime } from '../api/types'
import { EMPTY_VALUE } from './format'

const ZONE_SUFFIX = /(Z|[+-]\d{2}:?\d{2})$/i

/** The API sends UTC without a zone designator; without "Z" the browser would read it as local time. */
export function parseApiDate(value: ApiDateTime): Date {
  return new Date(ZONE_SUFFIX.test(value) ? value : `${value}Z`)
}

type DateInput = ApiDateTime | Date | null | undefined

function toDate(value: DateInput): Date | null {
  if (value === null || value === undefined) {
    return null
  }
  const date = typeof value === 'string' ? parseApiDate(value) : value
  return Number.isNaN(date.getTime()) ? null : date
}

const dateTimeFormat = new Intl.DateTimeFormat('pl-PL', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

const timeFormat = new Intl.DateTimeFormat('pl-PL', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

const dateFormat = new Intl.DateTimeFormat('pl-PL', { day: '2-digit', month: '2-digit', year: 'numeric' })

/** "14.12.2026, 14:02" in the browser time zone. */
export function formatDateTime(value: DateInput): string {
  const date = toDate(value)
  return date ? dateTimeFormat.format(date) : EMPTY_VALUE
}

/** "14:02:00" in the browser time zone. */
export function formatTime(value: DateInput): string {
  const date = toDate(value)
  return date ? timeFormat.format(date) : EMPTY_VALUE
}

/** "14.12.2026" in the browser time zone. */
export function formatDate(value: DateInput): string {
  const date = toDate(value)
  return date ? dateFormat.format(date) : EMPTY_VALUE
}

const dayMonthFormat = new Intl.DateTimeFormat('pl-PL', { day: '2-digit', month: '2-digit' })

/** "27.11" in the browser time zone, for chart axes. */
export function formatDayMonth(value: DateInput): string {
  const date = toDate(value)
  return date ? dayMonthFormat.format(date) : EMPTY_VALUE
}

/** "ostatnia próba 14.12.2026, 14:02" for a delivery; without an attempt yet "bez prób". */
export function formatLastAttempt(value: DateInput): string {
  const date = toDate(value)
  return date ? `ostatnia próba ${dateTimeFormat.format(date)}` : 'bez prób'
}
