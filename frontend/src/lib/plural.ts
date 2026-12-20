import { formatInt } from './format'

/**
 * Number with the matching Polish noun form: "1 reguła", "2 reguły", "5 reguł", "12 reguł", "22 reguły".
 * The "few" form applies to numbers ending in 2-4, except those ending in 12-14.
 */
export function pluralPl(n: number, one: string, few: string, many: string): string {
  const abs = Math.abs(n)
  const lastDigit = abs % 10
  const lastTwoDigits = abs % 100
  let form = many
  if (abs === 1) {
    form = one
  } else if (lastDigit >= 2 && lastDigit <= 4 && (lastTwoDigits < 12 || lastTwoDigits > 14)) {
    form = few
  }
  return `${formatInt(n)} ${form}`
}
