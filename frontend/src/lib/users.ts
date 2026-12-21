import type { Role, UserCreate } from '../api/types'
import { codeLabel } from './labels'

// Pure helpers of the user management screen (docs/FRONTEND.md 8.9).

export const PASSWORD_MIN_LENGTH = 8
export const PASSWORD_MAX_LENGTH = 128

const ROLE_DESCRIPTIONS: Record<Role, string> = {
  viewer: 'odczyt',
  steward: 'reguły i profilowanie',
  admin: 'połączenia i użytkownicy',
}

const ROLES: Role[] = ['viewer', 'steward', 'admin']

export const ROLE_OPTIONS: { value: Role; label: string }[] = ROLES.map((role) => ({
  value: role,
  label: `${codeLabel(role)} (${ROLE_DESCRIPTIONS[role]})`,
}))

/** Mirrors the API limits, so a too short password is reported before the request. */
export function validatePassword(password: string): string | null {
  if (password.length < PASSWORD_MIN_LENGTH) {
    return `Hasło musi mieć co najmniej ${PASSWORD_MIN_LENGTH} znaków.`
  }
  if (password.length > PASSWORD_MAX_LENGTH) {
    return `Hasło może mieć najwyżej ${PASSWORD_MAX_LENGTH} znaków.`
  }
  return null
}

export interface UserFormValues {
  email: string
  password: string
  role: Role
}

export const EMPTY_USER_FORM: UserFormValues = { email: '', password: '', role: 'viewer' }

/** Only a basic shape check; the API normalizes the address and validates it fully. */
export function buildUserCreatePayload(
  values: UserFormValues,
): { ok: true; payload: UserCreate } | { ok: false; error: string } {
  const email = values.email.trim()
  if (!email) {
    return { ok: false, error: 'Podaj adres e-mail.' }
  }
  if (!/^[^\s@]+@[^\s@]+$/.test(email)) {
    return { ok: false, error: 'Nieprawidłowy adres e-mail.' }
  }
  const passwordError = validatePassword(values.password)
  if (passwordError) {
    return { ok: false, error: passwordError }
  }
  return { ok: true, payload: { email, password: values.password, role: values.role } }
}
