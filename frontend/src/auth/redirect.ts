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
