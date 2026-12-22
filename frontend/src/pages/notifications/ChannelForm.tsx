import { useState, type FormEvent } from 'react'
import { createChannel, updateChannel } from '../../api/channels'
import type { NotificationChannel } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { Checkbox } from '../../components/ui/Checkbox'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import {
  NOTIFICATION_KINDS,
  SECRET_MAX_LENGTH,
  SECRET_MIN_LENGTH,
  buildChannelCreate,
  buildChannelUpdate,
  channelFormFrom,
  emptyChannelForm,
  toggleKind,
  type ChannelFormValues,
} from '../../lib/channels'
import { normalizeError } from '../../lib/errors'
import { NOTIFICATION_KIND_LABELS, codeLabel } from '../../lib/labels'

interface ChannelFormProps {
  databaseId: number
  /** Channel being edited; null creates a new one. */
  channel: NotificationChannel | null
  onSaved: (channel: NotificationChannel) => void
  onCancel: () => void
}

/**
 * The secret and the full address live only in this form's state: they are never put in the page
 * address, in storage or in logs, and the form is unmounted after saving.
 */
export function ChannelForm({ databaseId, channel, onSaved, onCancel }: ChannelFormProps) {
  const [values, setValues] = useState<ChannelFormValues>(() => (channel ? channelFormFrom(channel) : emptyChannelForm()))
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const editing = channel !== null

  function update<K extends keyof ChannelFormValues>(key: K, value: ChannelFormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
  }

  async function save(request: () => Promise<NotificationChannel>) {
    setSubmitting(true)
    setError(null)
    try {
      onSaved(await request())
    } catch (submitError) {
      // 422 from the SSRF check (local or private address) is shown as the API wrote it.
      setError(normalizeError(submitError).message)
      setSubmitting(false)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (channel) {
      const result = buildChannelUpdate(values, channel)
      if (!result.ok) {
        setError(result.error)
      } else if (Object.keys(result.payload).length === 0) {
        onCancel()
      } else {
        await save(() => updateChannel(channel.id, result.payload))
      }
      return
    }
    const result = buildChannelCreate(values)
    if (!result.ok) {
      setError(result.error)
      return
    }
    await save(() => createChannel(databaseId, result.payload))
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-3" noValidate>
      <Input
        label="Adres webhooka"
        type="url"
        mono
        autoComplete="off"
        spellCheck={false}
        placeholder={editing ? `bez zmian: ${channel.url_label}` : 'https://hooks.example.com/…'}
        hint={editing ? 'Puste pole zachowuje obecny adres (API pokazuje tylko host).' : 'http:// lub https://, adres publiczny.'}
        value={values.url}
        onChange={(event) => update('url', event.target.value)}
      />
      <Input
        label="Sekret podpisu"
        type="password"
        autoComplete="new-password"
        hint={
          editing
            ? 'Puste pole zachowuje obecny sekret. Sekret nie jest nigdy pokazywany.'
            : `Od ${SECRET_MIN_LENGTH} do ${SECRET_MAX_LENGTH} znaków; klucz HMAC-SHA256 nagłówka X-DQM-Signature.`
        }
        value={values.secret}
        onChange={(event) => update('secret', event.target.value)}
      />
      <fieldset className="flex flex-col gap-0.5">
        <legend className="mb-1 text-xs font-medium text-zinc-300">Rodzaje zdarzeń</legend>
        {NOTIFICATION_KINDS.map((kind) => (
          <Checkbox
            key={kind}
            label={`${NOTIFICATION_KIND_LABELS[kind]} (${codeLabel(kind)})`}
            checked={values.kinds.includes(kind)}
            onChange={(event) => update('kinds', toggleKind(values.kinds, kind, event.target.checked))}
          />
        ))}
      </fieldset>
      <Checkbox
        label="Aktywny (wysyła powiadomienia)"
        checked={values.isActive}
        onChange={(event) => update('isActive', event.target.checked)}
      />
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={submitting}>
          {submitting ? 'Zapisywanie…' : editing ? 'Zapisz zmiany' : 'Dodaj webhook'}
        </Button>
        <Button onClick={onCancel} disabled={submitting}>
          Anuluj
        </Button>
      </div>
    </form>
  )
}
