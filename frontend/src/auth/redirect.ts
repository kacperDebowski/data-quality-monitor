export const DEFAULT_PATH = '/dashboard'

/**
 * Returns the in-app path to open after login. Anything that could leave the
 * application (absolute URLs, protocol-relative "//host", backslashes) or lead
 * back to the login page falls back to the dashboard.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.includes('\\')) {
    return DEFAULT_PATH
  }
  if (next === '/login' || next.startsWith('/login?') || next.startsWith('/login/')) {
    return DEFAULT_PATH
  }
  return next
}

export function loginPathWithNext(currentPath: string): string {
  return `/login?next=${encodeURIComponent(currentPath)}`
}

/** Why the user has no session: never logged in or token expired, versus an explicit logout. */
export type AnonymousReason = 'no_session' | 'logout'

/**
 * Login page address for a user without a session. After an explicit logout the
 * user should not be sent back to the page they left, so `next` is dropped.
 */
export function loginRedirectPath(currentPath: string, reason: AnonymousReason): string {
  return reason === 'logout' ? '/login' : loginPathWithNext(currentPath)
}
