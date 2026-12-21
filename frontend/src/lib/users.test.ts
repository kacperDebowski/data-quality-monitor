import { describe, expect, it } from 'vitest'
import { EMPTY_USER_FORM, ROLE_OPTIONS, buildUserCreatePayload, validatePassword } from './users'

describe('validatePassword', () => {
  it('applies the API limits', () => {
    expect(validatePassword('1234567')).toBe('Hasło musi mieć co najmniej 8 znaków.')
    expect(validatePassword('12345678')).toBeNull()
    expect(validatePassword('x'.repeat(128))).toBeNull()
    expect(validatePassword('x'.repeat(129))).toBe('Hasło może mieć najwyżej 128 znaków.')
  })
})

describe('buildUserCreatePayload', () => {
  it('trims the e-mail and keeps the password as typed', () => {
    expect(
      buildUserCreatePayload({ email: '  Anna.Nowak@firma.pl ', password: ' tajne hasło ', role: 'steward' }),
    ).toEqual({ ok: true, payload: { email: 'Anna.Nowak@firma.pl', password: ' tajne hasło ', role: 'steward' } })
  })

  it('reports a missing or malformed e-mail and a short password', () => {
    expect(buildUserCreatePayload({ ...EMPTY_USER_FORM, password: '12345678' })).toEqual({
      ok: false,
      error: 'Podaj adres e-mail.',
    })
    expect(buildUserCreatePayload({ ...EMPTY_USER_FORM, email: 'anna', password: '12345678' }).ok).toBe(false)
    expect(buildUserCreatePayload({ ...EMPTY_USER_FORM, email: 'anna@firma.pl', password: 'krótkie' })).toEqual({
      ok: false,
      error: 'Hasło musi mieć co najmniej 8 znaków.',
    })
  })
})

describe('ROLE_OPTIONS', () => {
  it('shows role codes with a description', () => {
    expect(ROLE_OPTIONS.map((option) => option.label)).toEqual([
      'VIEWER (odczyt)',
      'STEWARD (reguły i profilowanie)',
      'ADMIN (połączenia i użytkownicy)',
    ])
  })
})
