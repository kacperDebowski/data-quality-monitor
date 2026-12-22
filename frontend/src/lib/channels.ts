import type { NotificationChannel, NotificationChannelCreate, NotificationChannelUpdate, NotificationKind } from '../api/types'
import { pluralPl } from './plural'

// Pure helpers of the webhook channels panel (docs/FRONTEND.md 8.8, ADR-046, ADR-048).

export const SECRET_MIN_LENGTH = 16
export const SECRET_MAX_LENGTH = 256
export const URL_MAX_LENGTH = 2000

/** Fixed order of the event kinds in the form and in the payload. */
export const NOTIFICATION_KINDS: NotificationKind[] = ['rule_failed', 'dqs_below_threshold', 'statistical_outlier']

export interface ChannelFormValues {
  /** Empty when editing means "unchanged": the API never returns the full address. */
  url: string
  /** Write only; empty when editing means "unchanged". */
  secret: string
  kinds: NotificationKind[]
  isActive: boolean
}

export type ChannelPayloadResult<T> = { ok: true; payload: T } | { ok: false; error: string }

/** Statistical outliers come with every deviation (ADR-039), so a new channel leaves them out. */
export function emptyChannelForm(): ChannelFormValues {
  return { url: '', secret: '', kinds: ['rule_failed', 'dqs_below_threshold'], isActive: true }
}

export function channelFormFrom(channel: NotificationChannel): ChannelFormValues {
  return { url: '', secret: '', kinds: orderKinds(channel.kinds), isActive: channel.is_active }
}

export function orderKinds(kinds: NotificationKind[]): NotificationKind[] {
  return NOTIFICATION_KINDS.filter((kind) => kinds.includes(kind))
}

export function toggleKind(kinds: NotificationKind[], kind: NotificationKind, checked: boolean): NotificationKind[] {
  return orderKinds(checked ? [...kinds, kind] : kinds.filter((item) => item !== kind))
}

function validateUrl(url: string, required: boolean): string | null {
  if (!url) {
    return required ? 'Podaj adres webhooka.' : null
  }
  if (!/^https?:\/\/\S+$/i.test(url)) {
    return 'Adres webhooka musi zaczynać się od http:// lub https:// i nie może zawierać spacji.'
  }
  if (url.length > URL_MAX_LENGTH) {
    return `Adres webhooka może mieć najwyżej ${URL_MAX_LENGTH} znaków.`
  }
  return null
}

function validateSecret(secret: string, required: boolean): string | null {
  if (!secret) {
    return required ? `Podaj sekret podpisu (od ${SECRET_MIN_LENGTH} do ${SECRET_MAX_LENGTH} znaków).` : null
  }
  if (secret.length < SECRET_MIN_LENGTH || secret.length > SECRET_MAX_LENGTH) {
    return `Sekret musi mieć od ${SECRET_MIN_LENGTH} do ${SECRET_MAX_LENGTH} znaków.`
  }
  return null
}

function validateKinds(kinds: NotificationKind[]): string | null {
  return kinds.length === 0 ? 'Wybierz co najmniej jeden rodzaj zdarzenia.' : null
}

export function buildChannelCreate(values: ChannelFormValues): ChannelPayloadResult<NotificationChannelCreate> {
  const url = values.url.trim()
  const error = validateUrl(url, true) ?? validateSecret(values.secret, true) ?? validateKinds(values.kinds)
  if (error) {
    return { ok: false, error }
  }
  return { ok: true, payload: { url, secret: values.secret, kinds: orderKinds(values.kinds), is_active: values.isActive } }
}

/** Only changed fields; an empty address or secret is left out, so the API keeps the current one. */
export function buildChannelUpdate(
  values: ChannelFormValues,
  channel: NotificationChannel,
): ChannelPayloadResult<NotificationChannelUpdate> {
  const url = values.url.trim()
  const error = validateUrl(url, false) ?? validateSecret(values.secret, false) ?? validateKinds(values.kinds)
  if (error) {
    return { ok: false, error }
  }
  const payload: NotificationChannelUpdate = {}
  if (url) {
    payload.url = url
  }
  if (values.secret) {
    payload.secret = values.secret
  }
  const kinds = orderKinds(values.kinds)
  if (kinds.join() !== orderKinds(channel.kinds).join()) {
    payload.kinds = kinds
  }
  if (values.isActive !== channel.is_active) {
    payload.is_active = values.isActive
  }
  return { ok: true, payload }
}

/** "1 webhook", "2 webhooki", "5 webhooków". */
export function channelCountLabel(count: number): string {
  return pluralPl(count, 'webhook', 'webhooki', 'webhooków')
}
