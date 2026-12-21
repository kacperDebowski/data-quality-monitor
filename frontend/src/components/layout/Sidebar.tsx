import { NavLink } from 'react-router-dom'
import type { Role } from '../../api/types'
import { ADMINS, RULE_EDITORS, hasRole } from '../../auth/permissions'
import { useAuth } from '../../auth/useAuth'
import { useConnections } from '../../context/useConnections'
import { useUnreadCount } from '../../hooks/useUnreadCount'
import { Select } from '../ui/Select'
import { Skeleton } from '../ui/Skeleton'
import { Logo } from './Logo'

interface NavItem {
  to: string
  label: string
  /** Roles that see the item; undefined means every logged-in user. */
  roles?: Role[]
  /** Shows the unread notifications badge. */
  unreadBadge?: boolean
}

const NAV_ITEMS: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/connections', label: 'Bazy danych' },
  { to: '/rules', label: 'Katalog reguł' },
  { to: '/executions', label: 'Historia wykonań' },
  { to: '/profiling', label: 'Profilowanie', roles: RULE_EDITORS },
  { to: '/notifications', label: 'Powiadomienia', unreadBadge: true },
  { to: '/users', label: 'Użytkownicy', roles: ADMINS },
]

function SourceSwitch() {
  const { connections, loading, error, selectedId, select } = useConnections()

  if (loading && connections.length === 0) {
    return (
      <div className="flex flex-col gap-1.5 px-1.5">
        <span className="text-[11px] font-medium tracking-[0.06em] text-zinc-400 uppercase">Baza danych</span>
        <Skeleton className="h-10 w-full" />
      </div>
    )
  }
  if (connections.length === 0) {
    return (
      <div className="flex flex-col gap-1.5 px-1.5">
        <span className="text-[11px] font-medium tracking-[0.06em] text-zinc-400 uppercase">Baza danych</span>
        <span className="text-[13px] text-zinc-400" title={error?.message}>
          {error ? 'Nie udało się pobrać źródeł.' : 'Brak źródeł danych'}
        </span>
      </div>
    )
  }
  return (
    <div className="px-1.5">
      <Select
        label="Baza danych"
        labelVariant="section"
        options={connections.map((connection) => ({ value: String(connection.id), label: connection.name }))}
        value={selectedId === null ? '' : String(selectedId)}
        onChange={(event) => select(Number(event.target.value))}
      />
    </div>
  )
}

// "anna.nowak@firma.pl" -> "AN", "admin@example.com" -> "AD".
function initialsFromEmail(email: string): string {
  const parts = email.split('@')[0].split(/[._-]+/).filter(Boolean)
  const initials = parts.length >= 2 ? parts[0][0] + parts[1][0] : (parts[0] ?? '?').slice(0, 2)
  return initials.toUpperCase()
}

function UnreadBadge() {
  const { count, label } = useUnreadCount()
  if (!count || !label) {
    return null
  }
  return (
    <span className="min-w-5 rounded-full bg-sky-400 px-1.5 text-center text-[11px] leading-5 font-semibold text-sky-950 tabular-nums">
      <span aria-hidden="true">{label}</span>
      <span className="sr-only">, nieprzeczytane: {label}</span>
    </span>
  )
}

export function Sidebar() {
  const { user, logout } = useAuth()
  if (!user) {
    return null
  }
  const items = NAV_ITEMS.filter((item) => !item.roles || hasRole(user, item.roles))

  return (
    <aside className="border-b border-zinc-800 lg:sticky lg:top-0 lg:h-screen lg:w-[232px] lg:shrink-0 lg:border-r lg:border-b-0">
      <nav aria-label="Nawigacja główna" className="flex h-full flex-col gap-[22px] overflow-y-auto px-3.5 py-[22px]">
        <div className="flex items-center gap-2.5 px-1.5">
          <Logo />
          <div className="flex flex-col leading-tight">
            <span className="text-sm font-semibold text-zinc-50">Data Quality</span>
            <span className="text-xs text-zinc-400">Monitor</span>
          </div>
        </div>

        <SourceSwitch />

        <ul className="flex flex-col gap-0.5">
          {items.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                className={({ isActive }) =>
                  `flex min-h-10 items-center justify-between rounded-lg px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 ${
                    isActive ? 'bg-zinc-800 font-medium text-zinc-50' : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
                  }`
                }
              >
                {item.label}
                {item.unreadBadge && <UnreadBadge />}
              </NavLink>
            </li>
          ))}
        </ul>

        <div className="mt-auto flex items-center gap-2.5 border-t border-zinc-800 px-1.5 pt-4">
          <div
            aria-hidden="true"
            className="flex size-[34px] shrink-0 items-center justify-center rounded-full bg-zinc-800 text-xs font-semibold text-zinc-200"
          >
            {initialsFromEmail(user.email)}
          </div>
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="truncate text-[13px]" title={user.email}>
              {user.email}
            </span>
            <span className="text-[11px] text-zinc-400">
              Rola: <span className="font-mono">{user.role.toUpperCase()}</span> ·{' '}
              <button
                type="button"
                onClick={logout}
                className="cursor-pointer underline hover:text-zinc-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400"
              >
                Wyloguj
              </button>
            </span>
          </div>
        </div>
      </nav>
    </aside>
  )
}
