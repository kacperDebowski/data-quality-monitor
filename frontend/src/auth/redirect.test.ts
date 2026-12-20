import { describe, expect, it } from 'vitest'
import { loginPathWithNext, loginRedirectPath, safeNextPath } from './redirect'

describe('safeNextPath', () => {
  it('keeps in-app paths with a query string', () => {
    expect(safeNextPath('/rules')).toBe('/rules')
    expect(safeNextPath('/executions?status=failed&offset=50')).toBe('/executions?status=failed&offset=50')
  })

  it('falls back to the dashboard for empty values', () => {
    expect(safeNextPath(null)).toBe('/dashboard')
    expect(safeNextPath(undefined)).toBe('/dashboard')
    expect(safeNextPath('')).toBe('/dashboard')
  })

  it('rejects paths that leave the application', () => {
    expect(safeNextPath('https://evil.example.com')).toBe('/dashboard')
    expect(safeNextPath('//evil.example.com')).toBe('/dashboard')
    expect(safeNextPath('/\\evil.example.com')).toBe('/dashboard')
    expect(safeNextPath('rules')).toBe('/dashboard')
  })

  it('does not return to the login page', () => {
    expect(safeNextPath('/login')).toBe('/dashboard')
    expect(safeNextPath('/login?next=%2Frules')).toBe('/dashboard')
  })
})

describe('loginPathWithNext', () => {
  it('encodes the current path with its query', () => {
    expect(loginPathWithNext('/executions?status=failed')).toBe('/login?next=%2Fexecutions%3Fstatus%3Dfailed')
  })

  it('round-trips through URLSearchParams and safeNextPath', () => {
    const query = loginPathWithNext('/rules?table=public.customers').split('?')[1]
    expect(safeNextPath(new URLSearchParams(query).get('next'))).toBe('/rules?table=public.customers')
  })
})

describe('loginRedirectPath', () => {
  it('keeps the current page in next when the session ended by itself', () => {
    expect(loginRedirectPath('/rules?table=public.customers', 'no_session')).toBe(
      '/login?next=%2Frules%3Ftable%3Dpublic.customers',
    )
  })

  it('returns the plain login page after an explicit logout', () => {
    expect(loginRedirectPath('/rules?table=public.customers', 'logout')).toBe('/login')
  })
})
