import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { deleteConnection, testConnection, updateConnection } from '../../api/connections'
import { getDashboard } from '../../api/dashboard'
import type { Connection, ConnectionUpdate } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import { Skeleton } from '../../components/ui/Skeleton'
import { Tag } from '../../components/ui/Tag'
import { useConnections } from '../../context/useConnections'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../lib/dates'
import { normalizeError } from '../../lib/errors'
import { formatDuration, formatPercent, fractionToPercentInput, percentInputToFraction } from '../../lib/format'
import { pluralPl } from '../../lib/plural'

interface TestOutcome {
  ok: boolean
  message: string
  version?: string
  fullVersion?: string
  durationMs?: number | null
}

interface ConnectionCardProps {
  connection: Connection
  canTest: boolean
  canManage: boolean
}

export function ConnectionCard({ connection, canTest, canManage }: ConnectionCardProps) {
  const navigate = useNavigate()
  const { select, reload: reloadConnections } = useConnections()
  const dashboard = useResource((signal) => getDashboard(connection.id, signal), [connection.id])

  const [testing, setTesting] = useState(false)
  const [testOutcome, setTestOutcome] = useState<TestOutcome | null>(null)

  const [editing, setEditing] = useState(false)
  const [editName, setEditName] = useState('')
  const [editThreshold, setEditThreshold] = useState('')
  const [editError, setEditError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const threshold = connection.dqs_alert_threshold
  const dqs = dashboard.data?.dqs ?? null
  const belowThreshold = threshold !== null && dqs !== null && dqs < threshold

  async function handleTest() {
    setTesting(true)
    setTestOutcome(null)
    try {
      const result = await testConnection(connection.id)
      setTestOutcome(
        result.ok
          ? {
              ok: true,
              message: result.message,
              // "15.8 (Debian 15.8-1.pgdg120+1)" -> "15.8"; the full string stays in the tooltip.
              version: result.server_version?.split(' ')[0],
              fullVersion: result.server_version ?? undefined,
              durationMs: result.duration_ms,
            }
          : { ok: false, message: result.message },
      )
    } catch (error) {
      setTestOutcome({ ok: false, message: normalizeError(error).message })
    } finally {
      setTesting(false)
    }
  }

  function openTarget(path: string) {
    select(connection.id)
    navigate(path)
  }

  function startEditing() {
    setEditName(connection.name)
    setEditThreshold(fractionToPercentInput(threshold))
    setEditError(null)
    setEditing(true)
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = editName.trim()
    if (!name) {
      setEditError('Nazwa nie może być pusta.')
      return
    }
    const parsedThreshold = percentInputToFraction(editThreshold)
    if (!parsedThreshold.ok) {
      setEditError(`Próg alertu DQS: ${parsedThreshold.error}`)
      return
    }
    const changes: ConnectionUpdate = {}
    if (name !== connection.name) {
      changes.name = name
    }
    if (parsedThreshold.value !== threshold) {
      changes.dqs_alert_threshold = parsedThreshold.value
    }
    if (Object.keys(changes).length === 0) {
      setEditing(false)
      return
    }
    setSaving(true)
    setEditError(null)
    try {
      await updateConnection(connection.id, changes)
      setEditing(false)
      reloadConnections()
    } catch (error) {
      setEditError(normalizeError(error).message)
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete() {
    setDeleteError(null)
    try {
      await deleteConnection(connection.id)
      setDeleteOpen(false)
      reloadConnections()
    } catch (error) {
      setDeleteError(normalizeError(error).message)
      // The source may already be gone (404 after deletion elsewhere); a fresh list drops the stale card.
      reloadConnections()
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h2 className="text-[17px] font-semibold [overflow-wrap:anywhere] text-zinc-50">{connection.name}</h2>
          <span className="font-mono text-xs break-all text-zinc-400">{connection.connection_uri}</span>
        </div>
        <div className="flex flex-col items-end gap-0.5">
          {dashboard.loading && !dashboard.data ? (
            <Skeleton className="h-7 w-20" />
          ) : dashboard.error ? (
            <span className="text-[13px] text-zinc-400" title={dashboard.error.message}>
              DQS niedostępny
            </span>
          ) : (
            <span
              className={`text-[28px] leading-none font-semibold tabular-nums ${belowThreshold ? 'text-orange-300' : 'text-zinc-50'}`}
            >
              {formatPercent(dqs)}
            </span>
          )}
          <span className="text-xs text-zinc-400">DQS</span>
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        <Tag variant="chip">
          {threshold === null ? 'Alert DQS wyłączony' : `Próg alertu DQS: ${formatPercent(threshold)}`}
        </Tag>
        {dashboard.data && (
          <Tag variant="chip">
            {pluralPl(dashboard.data.rules_total, 'reguła', 'reguły', 'reguł')} · {dashboard.data.rules_scored} z wynikiem
          </Tag>
        )}
        <Tag variant="chip">Dodano {formatDate(connection.created_at)}</Tag>
      </div>

      {testOutcome && (
        <InlineAlert tone={testOutcome.ok ? 'success' : 'error'}>
          {testOutcome.ok ? (
            <span>
              Połączenie działa
              {testOutcome.version && (
                <>
                  {' · '}
                  <span className="font-mono text-xs" title={testOutcome.fullVersion}>
                    PostgreSQL {testOutcome.version}
                  </span>
                </>
              )}
              {testOutcome.durationMs !== undefined && testOutcome.durationMs !== null && ` · ${formatDuration(testOutcome.durationMs)}`}
            </span>
          ) : (
            <span>{testOutcome.message}</span>
          )}
        </InlineAlert>
      )}

      {editing ? (
        <form onSubmit={handleSave} noValidate className="flex flex-col gap-3 rounded-lg border border-zinc-800 bg-zinc-950/40 p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input label="Nazwa" value={editName} onChange={(event) => setEditName(event.target.value)} required />
            <Input
              label="Próg alertu DQS (%)"
              type="number"
              min={0}
              max={100}
              step={0.1}
              value={editThreshold}
              onChange={(event) => setEditThreshold(event.target.value)}
              hint="Puste pole wyłącza alert."
            />
          </div>
          {editError && <InlineAlert tone="error">{editError}</InlineAlert>}
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? 'Zapisywanie…' : 'Zapisz zmiany'}
            </Button>
            <Button onClick={() => setEditing(false)} disabled={saving}>
              Anuluj
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          {canTest && (
            <Button onClick={handleTest} disabled={testing}>
              {testing ? 'Testowanie…' : 'Testuj połączenie'}
            </Button>
          )}
          <Button onClick={() => openTarget('/dashboard')}>Dashboard</Button>
          {canTest && <Button onClick={() => openTarget('/profiling')}>Profilowanie</Button>}
          {canManage && <Button onClick={startEditing}>Edytuj nazwę i próg</Button>}
          {canManage && (
            <Button
              variant="danger"
              className="ml-auto"
              onClick={() => {
                setDeleteError(null)
                setDeleteOpen(true)
              }}
            >
              Usuń
            </Button>
          )}
        </div>
      )}

      {canManage && (
        <ConfirmDialog
          open={deleteOpen}
          title={`Usunąć połączenie „${connection.name}”?`}
          description="Usunięcie połączenia usuwa również jego reguły i historię wykonań."
          confirmLabel="Usuń połączenie"
          error={deleteError}
          onConfirm={handleDelete}
          onCancel={() => setDeleteOpen(false)}
        />
      )}
    </Card>
  )
}
