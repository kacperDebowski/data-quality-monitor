import axios from 'axios'

export interface ApiError {
  /** HTTP status, or null when the server did not respond or the request was cancelled. */
  status: number | null
  message: string
}

const VALUE_ERROR_PREFIX = 'Value error, '

const STATUS_MESSAGES: Record<number, string> = {
  401: 'Wymagane zalogowanie (brak, nieprawidłowy lub wygasły token).',
  403: 'Brak uprawnień do tej operacji.',
  404: 'Nie znaleziono zasobu.',
  422: 'Nieprawidłowe dane.',
}

function stripValueErrorPrefix(message: string): string {
  return message.startsWith(VALUE_ERROR_PREFIX) ? message.slice(VALUE_ERROR_PREFIX.length) : message
}

// FastAPI returns `detail` as a string or, for request validation, as a list of {loc, msg, type}.
function messageFromDetail(detail: unknown): string | null {
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item: unknown) =>
        typeof item === 'object' && item !== null && 'msg' in item && typeof item.msg === 'string'
          ? stripValueErrorPrefix(item.msg)
          : null,
      )
      .filter((message): message is string => Boolean(message))
    return messages.length > 0 ? messages.join('; ') : null
  }
  return null
}

function messageForStatus(status: number): string {
  if (status >= 500) {
    return `Błąd serwera API (kod ${status}).`
  }
  return STATUS_MESSAGES[status] ?? `Żądanie zakończyło się błędem (kod ${status}).`
}

export function normalizeError(error: unknown): ApiError {
  if (axios.isCancel(error)) {
    return { status: null, message: 'Żądanie zostało anulowane.' }
  }
  if (axios.isAxiosError(error)) {
    if (error.response) {
      const { status, data } = error.response
      const detail = typeof data === 'object' && data !== null && 'detail' in data ? data.detail : undefined
      return { status, message: messageFromDetail(detail) ?? messageForStatus(status) }
    }
    if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
      return { status: null, message: 'Serwer API nie odpowiedział w ciągu 30 s.' }
    }
    return { status: null, message: 'Brak połączenia z serwerem API.' }
  }
  return { status: null, message: 'Wystąpił nieoczekiwany błąd.' }
}
