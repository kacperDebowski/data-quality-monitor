import { AxiosError, AxiosHeaders, CanceledError, type AxiosResponse } from 'axios'
import { describe, expect, it } from 'vitest'
import { normalizeError } from './errors'

function httpError(status: number, data: unknown): AxiosError {
  const config = { headers: new AxiosHeaders() }
  const response: AxiosResponse = { status, statusText: '', headers: {}, config, data }
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', config, {}, response)
}

describe('normalizeError', () => {
  it('keeps a string detail unchanged', () => {
    expect(normalizeError(httpError(401, { detail: 'Nieprawidłowy e-mail lub hasło.' }))).toEqual({
      status: 401,
      message: 'Nieprawidłowy e-mail lub hasło.',
    })
  })

  it('joins validation messages and strips the "Value error, " prefix', () => {
    const detail = [
      { loc: ['body', 'connection_uri'], msg: 'Value error, Obsługiwany jest tylko PostgreSQL.', type: 'value_error' },
      { loc: ['body', 'name'], msg: 'Field required', type: 'missing' },
    ]
    expect(normalizeError(httpError(422, { detail }))).toEqual({
      status: 422,
      message: 'Obsługiwany jest tylko PostgreSQL.; Field required',
    })
  })

  it('falls back to a message for the status when detail is missing', () => {
    expect(normalizeError(httpError(403, {}))).toEqual({ status: 403, message: 'Brak uprawnień do tej operacji.' })
    expect(normalizeError(httpError(500, 'Internal Server Error'))).toEqual({
      status: 500,
      message: 'Błąd serwera API (kod 500).',
    })
    expect(normalizeError(httpError(422, { detail: [] })).message).toBe('Nieprawidłowe dane.')
  })

  it('reports a missing server response as a network error', () => {
    const error = new AxiosError('Network Error', 'ERR_NETWORK')
    expect(normalizeError(error)).toEqual({ status: null, message: 'Brak połączenia z serwerem API.' })
  })

  it('reports a timeout', () => {
    const error = new AxiosError('timeout of 30000ms exceeded', 'ECONNABORTED')
    expect(normalizeError(error)).toEqual({ status: null, message: 'Serwer API nie odpowiedział w ciągu 30 s.' })
  })

  it('reports a cancelled request', () => {
    expect(normalizeError(new CanceledError())).toEqual({ status: null, message: 'Żądanie zostało anulowane.' })
  })

  it('handles errors that do not come from Axios', () => {
    expect(normalizeError(new Error('boom'))).toEqual({ status: null, message: 'Wystąpił nieoczekiwany błąd.' })
  })
})
