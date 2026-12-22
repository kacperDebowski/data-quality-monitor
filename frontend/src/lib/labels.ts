import type { CheckType, DeliveryStatus, Dimension, NotificationKind } from '../api/types'

/** Technical code shown in monospace, e.g. "null_check" -> "NULL_CHECK". */
export function codeLabel(value: string): string {
  return value.toUpperCase()
}

export const CHECK_TYPE_LABELS: Record<CheckType, string> = {
  null_check: 'Braki wartości',
  duplicate: 'Duplikaty',
  regex: 'Format',
  range: 'Zakres',
  foreign_key: 'Klucz obcy',
}

export const CHECK_TYPE_FORM_LABELS: Record<CheckType, string> = {
  null_check: 'Braki wartości (NULL_CHECK)',
  duplicate: 'Duplikaty (DUPLICATE)',
  regex: 'Format, wyrażenie regularne (REGEX)',
  range: 'Zakres wartości (RANGE)',
  foreign_key: 'Klucz obcy (FOREIGN_KEY)',
}

export const DIMENSION_LABELS: Record<Dimension, string> = {
  completeness: 'Kompletność',
  uniqueness: 'Unikalność',
  consistency: 'Spójność',
  format: 'Formaty',
}

export const NOTIFICATION_KIND_LABELS: Record<NotificationKind, string> = {
  statistical_outlier: 'Odchylenie statystyczne',
  rule_failed: 'Reguła nie przeszła',
  dqs_below_threshold: 'DQS poniżej progu',
}

export const DELIVERY_STATUS_LABELS: Record<DeliveryStatus, string> = {
  sent: 'Dostarczono',
  pending: 'W kolejce',
  failed: 'Nie udało się dostarczyć',
}

const ANOMALY_CATEGORY_LABELS: Record<string, string> = {
  ...CHECK_TYPE_LABELS,
  custom_sql: 'Własne SQL',
}

/** Label of a key of anomalies_by_category; an unknown key falls back to its code. */
export function anomalyCategoryLabel(category: string): string {
  return ANOMALY_CATEGORY_LABELS[category] ?? codeLabel(category)
}
