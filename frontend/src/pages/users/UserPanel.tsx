import { useState, type FormEvent, type Ref } from 'react'
import { createUser, updateUser } from '../../api/users'
import type { Role, User } from '../../api/types'
import { SIDE_PANEL_LAYOUTS } from '../../lib/layout'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { normalizeError } from '../../lib/errors'
import {
  EMPTY_USER_FORM,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  ROLE_OPTIONS,
  buildUserCreatePayload,
  validatePassword,
  type UserFormValues,
} from '../../lib/users'

const PASSWORD_HINT = `Od ${PASSWORD_MIN_LENGTH} do ${PASSWORD_MAX_LENGTH} znaków.`

interface UserPanelProps {
  /** User whose password is being changed; null shows the "Nowy użytkownik" form. */
  passwordUser: User | null
  onCreated: (user: User) => void
  onPasswordChanged: (user: User) => void
  onCancelPassword: () => void
  /** Heading of the password form, focused when the panel is brought into view. */
  passwordHeadingRef?: Ref<HTMLHeadingElement>
}

export function UserPanel({
  passwordUser,
  onCreated,
  onPasswordChanged,
  onCancelPassword,
  passwordHeadingRef,
}: UserPanelProps) {
  return (
    <div className={SIDE_PANEL_LAYOUTS.users.stickyClass}>
      {passwordUser ? (
        <Card title="Zmiana hasła" titleRef={passwordHeadingRef}>
          <PasswordForm key={passwordUser.id} user={passwordUser} onChanged={onPasswordChanged} onCancel={onCancelPassword} />
        </Card>
      ) : (
        <Card title="Nowy użytkownik">
          <NewUserForm onCreated={onCreated} />
        </Card>
      )}
    </div>
  )
}

function NewUserForm({ onCreated }: { onCreated: (user: User) => void }) {
  const [values, setValues] = useState<UserFormValues>(EMPTY_USER_FORM)
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function update<K extends keyof UserFormValues>(key: K, value: UserFormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
    setCreated(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const result = buildUserCreatePayload(values)
    if (!result.ok) {
      setError(result.error)
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const user = await createUser(result.payload)
      setValues(EMPTY_USER_FORM)
      setCreated(`Dodano użytkownika ${user.email}.`)
      onCreated(user)
    } catch (submitError) {
      setError(normalizeError(submitError).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
      <Input
        label="E-mail"
        type="email"
        autoComplete="off"
        maxLength={255}
        value={values.email}
        onChange={(event) => update('email', event.target.value)}
      />
      <Input
        label="Hasło"
        type="password"
        autoComplete="new-password"
        hint={PASSWORD_HINT}
        value={values.password}
        onChange={(event) => update('password', event.target.value)}
      />
      <Select
        label="Rola"
        options={ROLE_OPTIONS}
        value={values.role}
        onChange={(event) => update('role', event.target.value as Role)}
      />
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      {created && <InlineAlert tone="success">{created}</InlineAlert>}
      <Button type="submit" variant="primary" disabled={submitting}>
        {submitting ? 'Dodawanie…' : 'Dodaj użytkownika'}
      </Button>
    </form>
  )
}

interface PasswordFormProps {
  user: User
  onChanged: (user: User) => void
  onCancel: () => void
}

function PasswordForm({ user, onChanged, onCancel }: PasswordFormProps) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const passwordError = validatePassword(password)
    if (passwordError) {
      setError(passwordError)
      return
    }
    setSaving(true)
    setError(null)
    try {
      onChanged(await updateUser(user.id, { password }))
    } catch (saveError) {
      setError(normalizeError(saveError).message)
      setSaving(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
      <p className="text-[13px] break-all text-zinc-300">{user.email}</p>
      <Input
        label="Nowe hasło"
        type="password"
        autoComplete="new-password"
        hint={PASSWORD_HINT}
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={saving}>
          {saving ? 'Zapisywanie…' : 'Zapisz hasło'}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          Anuluj
        </Button>
      </div>
    </form>
  )
}
