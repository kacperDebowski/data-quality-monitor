import type { Role, User } from '../api/types'

// Role groups of the API (docs/FRONTEND.md, section 5.2). The interface only hides actions;
// the backend still authorizes every request.

/** Rules, connection tests, source schema, profiling and acknowledging notifications. */
export const RULE_EDITORS: Role[] = ['steward', 'admin']

/** Creating, editing and deleting connections; user management. */
export const ADMINS: Role[] = ['admin']

export function hasRole(user: User | null | undefined, roles: Role[]): boolean {
  return Boolean(user && roles.includes(user.role))
}
