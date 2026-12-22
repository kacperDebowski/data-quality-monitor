import { useRef, useState } from 'react'
import { listUsers, updateUser } from '../api/users'
import type { Role, User, UserUpdate } from '../api/types'
import { useAuth } from '../auth/useAuth'
import { usePanelReveal } from '../hooks/useMediaQuery'
import { SIDE_PANEL_LAYOUTS } from '../lib/layout'
import { PageHeader } from '../components/layout/PageHeader'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Checkbox } from '../components/ui/Checkbox'
import { DataTable, type DataTableColumn } from '../components/ui/DataTable'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { InlineAlert } from '../components/ui/InlineAlert'
import { Select } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { useResource } from '../hooks/useResource'
import { formatDate } from '../lib/dates'
import { normalizeError } from '../lib/errors'
import { codeLabel } from '../lib/labels'
import { ROLE_OPTIONS } from '../lib/users'
import { UserPanel } from './users/UserPanel'

const SELF_HINT = 'Własnej roli i aktywności nie można zmienić; poproś innego administratora.'

const ROLE_CODE_OPTIONS = ROLE_OPTIONS.map((option) => ({ value: option.value, label: codeLabel(option.value) }))

interface Notice {
  key: string
  tone: 'success' | 'error'
  message: string
}

export function UsersPage() {
  const { user: currentUser } = useAuth()
  const users = useResource((signal) => listUsers(signal), [])
  // Changes being saved, shown in the controls until the reloaded list arrives. The controls are not
  // disabled meanwhile, because disabling them would drop keyboard focus; further changes are ignored.
  const [overrides, setOverrides] = useState<Record<number, UserUpdate>>({})
  const savingIds = useRef(new Set<number>())
  const [seenUsers, setSeenUsers] = useState(users.data)
  if (users.data !== seenUsers) {
    setSeenUsers(users.data)
    setOverrides((current) =>
      Object.fromEntries(Object.entries(current).filter(([id]) => savingIds.current.has(Number(id)))),
    )
  }
  const [notices, setNotices] = useState<Notice[]>([])
  const [passwordUserId, setPasswordUserId] = useState<number | null>(null)
  const passwordUser = users.data?.find((user) => user.id === passwordUserId) ?? null
  const { headingRef: panelHeadingRef, requestReveal: revealPanel } = usePanelReveal(
    SIDE_PANEL_LAYOUTS.users.minWidth,
    passwordUser?.id ?? null,
  )

  function showNotice(notice: Notice) {
    setNotices((current) => [...current.filter((item) => item.key !== notice.key), notice])
  }

  function dismissNotice(key: string) {
    setNotices((current) => current.filter((item) => item.key !== key))
  }

  async function handleUpdate(user: User, changes: UserUpdate) {
    if (savingIds.current.has(user.id)) {
      return
    }
    const key = `user-${user.id}`
    savingIds.current.add(user.id)
    setOverrides((current) => ({ ...current, [user.id]: changes }))
    try {
      await updateUser(user.id, changes)
      dismissNotice(key)
    } catch (error) {
      // 409 messages (last active admin) are shown as the API wrote them.
      showNotice({ key, tone: 'error', message: `${user.email}: ${normalizeError(error).message}` })
      setOverrides((current) => {
        const next = { ...current }
        delete next[user.id]
        return next
      })
    } finally {
      savingIds.current.delete(user.id)
      // Also after an error, so the controls return to the server state.
      users.reload()
    }
  }

  function handleCreated(user: User) {
    dismissNotice(`user-${user.id}`)
    users.reload()
  }

  function handlePasswordChanged(user: User) {
    setPasswordUserId(null)
    showNotice({ key: `user-${user.id}`, tone: 'success', message: `Zmieniono hasło użytkownika ${user.email}.` })
  }

  const columns: DataTableColumn<User>[] = [
    {
      key: 'email',
      header: 'E-mail',
      render: (user) => (
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className={`break-all ${user.is_active ? 'text-zinc-50' : 'text-zinc-400'}`}>{user.email}</span>
          {user.id === currentUser?.id && <span className="text-xs text-zinc-400">to Ty</span>}
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Rola',
      render: (user) => {
        const self = user.id === currentUser?.id
        return (
          <div className="w-36" title={self ? SELF_HINT : undefined}>
            <Select
              label={`Rola użytkownika ${user.email}`}
              hideLabel
              options={ROLE_CODE_OPTIONS}
              value={overrides[user.id]?.role ?? user.role}
              disabled={self}
              aria-busy={user.id in overrides ? true : undefined}
              onChange={(event) => handleUpdate(user, { role: event.target.value as Role })}
            />
          </div>
        )
      },
    },
    {
      key: 'active',
      header: 'Aktywny',
      render: (user) => {
        const self = user.id === currentUser?.id
        return (
          <div title={self ? SELF_HINT : undefined}>
            <Checkbox
              label="Aktywne konto"
              checked={overrides[user.id]?.is_active ?? user.is_active}
              disabled={self}
              aria-busy={user.id in overrides ? true : undefined}
              onChange={(event) => handleUpdate(user, { is_active: event.target.checked })}
            />
          </div>
        )
      },
    },
    {
      key: 'created',
      header: 'Utworzono',
      className: 'whitespace-nowrap',
      render: (user) => formatDate(user.created_at),
    },
    {
      key: 'password',
      header: <span className="sr-only">Akcje</span>,
      align: 'right',
      render: (user) => (
        <Button
          size="sm"
          onClick={() => {
            setPasswordUserId(user.id)
            revealPanel(user.id)
          }}
          aria-label={`Zmień hasło użytkownika ${user.email}`}
        >
          Zmień hasło
        </Button>
      ),
    },
  ]

  let content
  if (users.loading && !users.data) {
    content = (
      <div className="flex flex-col gap-3" aria-busy="true">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-10 w-full" />
        ))}
      </div>
    )
  } else if (users.error && !users.data) {
    content = <ErrorState message={users.error.message} onRetry={users.reload} />
  } else if (!users.data || users.data.length === 0) {
    content = <EmptyState title="Brak użytkowników." />
  } else {
    content = (
      <DataTable
        caption="Użytkownicy aplikacji"
        columns={columns}
        rows={users.data}
        rowKey={(user) => user.id}
        selectedKey={passwordUserId}
        compact
      />
    )
  }

  return (
    <>
      <PageHeader context="Konta i role (ADMIN)" title="Użytkownicy" />
      <div className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${SIDE_PANEL_LAYOUTS.users.gridClass}`}>
        <Card className="min-w-0">
          {notices.map((notice) => (
            <InlineAlert key={notice.key} tone={notice.tone} onDismiss={() => dismissNotice(notice.key)}>
              {notice.message}
            </InlineAlert>
          ))}
          {users.error && users.data && <InlineAlert tone="error">{users.error.message}</InlineAlert>}
          {content}
          <p className="text-xs text-zinc-400">
            Zmiana roli i aktywności zapisuje się od razu. {SELF_HINT} Role: VIEWER (odczyt), STEWARD (reguły,
            profilowanie, potwierdzanie powiadomień), ADMIN (dodatkowo połączenia i użytkownicy).
          </p>
        </Card>
        <UserPanel
          passwordUser={passwordUser}
          onCreated={handleCreated}
          onPasswordChanged={handlePasswordChanged}
          onCancelPassword={() => setPasswordUserId(null)}
          passwordHeadingRef={panelHeadingRef}
        />
      </div>
    </>
  )
}
