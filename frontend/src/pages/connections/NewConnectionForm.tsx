import { useState, type FormEvent } from 'react'
import { createConnection } from '../../api/connections'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import { useConnections } from '../../context/useConnections'
import { normalizeError } from '../../lib/errors'
import { percentInputToFraction } from '../../lib/format'

export function NewConnectionForm() {
  const { reload } = useConnections()
  const [name, setName] = useState('')
  const [uri, setUri] = useState('')
  const [threshold, setThreshold] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  function clear() {
    setName('')
    setUri('')
    setThreshold('')
    setError(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSuccess(null)
    const trimmedName = name.trim()
    // The API accepts an empty name, so the form requires one itself.
    if (!trimmedName) {
      setError('Podaj nazwę połączenia.')
      return
    }
    const parsedThreshold = percentInputToFraction(threshold)
    if (!parsedThreshold.ok) {
      setError(`Próg alertu DQS: ${parsedThreshold.error}`)
      return
    }
    setSaving(true)
    setError(null)
    try {
      const created = await createConnection({
        name: trimmedName,
        connection_uri: uri.trim(),
        dqs_alert_threshold: parsedThreshold.value,
      })
      clear()
      setSuccess(`Dodano połączenie „${created.name}”.`)
      reload()
    } catch (submitError) {
      setError(normalizeError(submitError).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card title="Nowe połączenie">
      <form onSubmit={handleSubmit} onReset={clear} className="flex flex-col gap-4" noValidate>
        <Input
          label="Nazwa"
          placeholder="np. Hurtownia produkcyjna"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
          required
        />
        <Input
          label="Adres URI PostgreSQL"
          mono
          placeholder="postgresql://uzytkownik:haslo@host:5432/baza"
          value={uri}
          onChange={(event) => setUri(event.target.value)}
          autoComplete="off"
          spellCheck={false}
          required
          hint="Adres jest szyfrowany (Fernet), a API zwraca go z zamaskowanym hasłem. Po zapisaniu nie można go zmienić."
        />
        <Input
          label="Próg alertu DQS (%)"
          type="number"
          min={0}
          max={100}
          step={0.1}
          placeholder="90"
          value={threshold}
          onChange={(event) => setThreshold(event.target.value)}
          hint="Puste pole wyłącza alert DQS_BELOW_THRESHOLD."
        />
        <div className="flex gap-2.5 rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-xs leading-normal text-zinc-300">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="mt-0.5 shrink-0">
            <circle cx="8" cy="8" r="6.5" fill="none" className="stroke-sky-400" strokeWidth="1.5" />
            <path d="M8 7v4M8 5v.01" className="stroke-sky-400" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
          <span className="min-w-0 [overflow-wrap:anywhere]">
            Użyj konta z uprawnieniem tylko <span className="font-mono">SELECT</span>. Skrypt:{' '}
            <span className="font-mono">docs/source_readonly_role.sql</span>.
          </span>
        </div>
        {error && <InlineAlert tone="error">{error}</InlineAlert>}
        {success && <InlineAlert tone="success">{success}</InlineAlert>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" disabled={saving}>
            {saving ? 'Zapisywanie…' : 'Zapisz połączenie'}
          </Button>
          <Button type="reset" disabled={saving}>
            Wyczyść
          </Button>
        </div>
      </form>
    </Card>
  )
}
