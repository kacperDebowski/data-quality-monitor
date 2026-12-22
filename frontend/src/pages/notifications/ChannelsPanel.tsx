import { useEffect, useRef, useState, type Ref } from 'react'
import { deleteChannel, sendTestMessage } from '../../api/channels'
import type { NotificationChannel } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Skeleton } from '../../components/ui/Skeleton'
import { Tag } from '../../components/ui/Tag'
import { useMediaQuery } from '../../hooks/useMediaQuery'
import type { Resource } from '../../hooks/useResource'
import { channelCountLabel, orderKinds } from '../../lib/channels'
import { normalizeError } from '../../lib/errors'
import { formatDuration } from '../../lib/format'
import { NOTIFICATION_KIND_LABELS } from '../../lib/labels'
import { REDUCED_MOTION_QUERY, SIDE_PANEL_LAYOUTS } from '../../lib/layout'
import { ChannelForm } from './ChannelForm'

type FormState = { kind: 'closed' } | { kind: 'new' } | { kind: 'edit'; channel: NotificationChannel }

interface TestOutcome {
  ok: boolean
  message: string
}

interface ChannelsPanelProps {
  databaseId: number
  channels: Resource<NotificationChannel[] | null>
  /** Panel heading, focused when the admin opens the panel from the page header. */
  headingRef: Ref<HTMLHeadingElement>
}

/** Webhook channels of the selected source (admin only, ADR-046). */
export function ChannelsPanel({ databaseId, channels, headingRef }: ChannelsPanelProps) {
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const [form, setForm] = useState<FormState>({ kind: 'closed' })
  const [notice, setNotice] = useState<string | null>(null)
  const [testingId, setTestingId] = useState<number | null>(null)
  const [testOutcomes, setTestOutcomes] = useState<Record<number, TestOutcome>>({})
  const [deleteTarget, setDeleteTarget] = useState<NotificationChannel | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  // Focus follows the user's action: to the opened form, or back to the panel heading when it closes.
  const formHeadingRef = useRef<HTMLHeadingElement>(null)
  const panelHeadingRef = useRef<HTMLHeadingElement | null>(null)
  const pendingFocus = useRef<'form' | 'panel' | null>(null)
  // Also re-runs the focus effect when the form state stays the same, e.g. after deleting a channel.
  const [focusRequests, setFocusRequests] = useState(0)
  const formKey = form.kind === 'edit' ? `edit-${form.channel.id}` : form.kind

  useEffect(() => {
    const target = pendingFocus.current === 'form' ? formHeadingRef.current : pendingFocus.current === 'panel' ? panelHeadingRef.current : null
    if (!target) {
      return
    }
    pendingFocus.current = null
    target.scrollIntoView({ block: 'nearest', behavior: reducedMotion ? 'auto' : 'smooth' })
    target.focus({ preventScroll: true })
  }, [formKey, focusRequests, reducedMotion])

  function requestFocus(target: 'form' | 'panel') {
    pendingFocus.current = target
    setFocusRequests((current) => current + 1)
  }

  function setPanelHeading(element: HTMLHeadingElement | null) {
    panelHeadingRef.current = element
    if (typeof headingRef === 'function') {
      headingRef(element)
    } else if (headingRef) {
      headingRef.current = element
    }
  }

  function openForm(next: FormState) {
    requestFocus('form')
    setNotice(null)
    setForm(next)
  }

  function closeForm(message: string | null = null) {
    requestFocus('panel')
    setNotice(message)
    setForm({ kind: 'closed' })
  }

  function handleSaved(channel: NotificationChannel) {
    closeForm(form.kind === 'edit' ? `Zapisano zmiany webhooka ${channel.url_label}.` : `Dodano webhook ${channel.url_label}.`)
    channels.reload()
  }

  async function handleTest(channel: NotificationChannel) {
    setTestingId(channel.id)
    try {
      const result = await sendTestMessage(channel.id)
      const duration = result.duration_ms !== null ? ` · ${formatDuration(result.duration_ms)}` : ''
      setTestOutcomes((current) => ({ ...current, [channel.id]: { ok: result.ok, message: `${result.message}${duration}` } }))
    } catch (error) {
      setTestOutcomes((current) => ({ ...current, [channel.id]: { ok: false, message: normalizeError(error).message } }))
    } finally {
      setTestingId(null)
    }
  }

  function dismissTest(channelId: number) {
    setTestOutcomes((current) => {
      const next = { ...current }
      delete next[channelId]
      return next
    })
  }

  async function handleDelete() {
    if (!deleteTarget) {
      return
    }
    try {
      await deleteChannel(deleteTarget.id)
      const label = deleteTarget.url_label
      setDeleteTarget(null)
      setDeleteError(null)
      if (form.kind === 'edit' && form.channel.id === deleteTarget.id) {
        setForm({ kind: 'closed' })
      }
      setNotice(`Usunięto webhook ${label}.`)
      // The dialog returns focus to the "Usuń" button of a channel that no longer exists.
      requestFocus('panel')
      channels.reload()
    } catch (error) {
      setDeleteError(normalizeError(error).message)
    }
  }

  const list = channels.data ?? []
  let content
  if (channels.loading && !channels.data) {
    content = (
      <div className="flex flex-col gap-2" aria-busy="true">
        <Skeleton className="h-5 w-48" />
        <Skeleton className="h-4 w-full" />
      </div>
    )
  } else if (channels.error && !channels.data) {
    content = <ErrorState message={channels.error.message} onRetry={channels.reload} />
  } else if (list.length === 0) {
    content = (
      <EmptyState
        title="Brak webhooków"
        description="Powiadomienia tej bazy są widoczne tylko w aplikacji. Dodaj webhook, aby wysyłać je na zewnątrz."
      />
    )
  } else {
    content = (
      <ul className="flex flex-col gap-3">
        {list.map((channel) => {
          const outcome = testOutcomes[channel.id]
          return (
            <li key={channel.id} className="flex flex-col gap-2 rounded-lg border border-zinc-800 p-3">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-[13px] font-medium text-zinc-50">Webhook</span>
                <Tag tone={channel.is_active ? 'success' : 'neutral'}>{channel.is_active ? 'Aktywny' : 'Wyłączony'}</Tag>
              </div>
              <span className="font-mono text-xs break-all text-zinc-300">{channel.url_label}</span>
              <ul className="flex flex-wrap gap-1.5" aria-label="Rodzaje zdarzeń">
                {orderKinds(channel.kinds).map((kind) => (
                  <li key={kind}>
                    <Tag variant="chip">{NOTIFICATION_KIND_LABELS[kind]}</Tag>
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  onClick={() => openForm({ kind: 'edit', channel })}
                  aria-label={`Edytuj webhook ${channel.url_label}`}
                >
                  Edytuj
                </Button>
                <Button
                  size="sm"
                  onClick={() => handleTest(channel)}
                  disabled={testingId !== null}
                  aria-label={`Wyślij wiadomość testową do ${channel.url_label}`}
                >
                  {testingId === channel.id ? 'Wysyłanie…' : 'Wyślij wiadomość testową'}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() => {
                    setDeleteError(null)
                    setDeleteTarget(channel)
                  }}
                  aria-label={`Usuń webhook ${channel.url_label}`}
                >
                  Usuń
                </Button>
              </div>
              {outcome && (
                <InlineAlert tone={outcome.ok ? 'success' : 'error'} onDismiss={() => dismissTest(channel.id)}>
                  {outcome.ok ? 'Wiadomość testowa dostarczona: ' : 'Wiadomość testowa nie dotarła: '}
                  {outcome.message}
                </InlineAlert>
              )}
            </li>
          )
        })}
      </ul>
    )
  }

  return (
    <div className={SIDE_PANEL_LAYOUTS.notifications.stickyClass}>
      <Card
        title="Kanały dostarczania"
        titleRef={setPanelHeading}
        actions={
          form.kind === 'closed' && (
            <Button size="sm" variant="primary" onClick={() => openForm({ kind: 'new' })}>
              Nowy webhook
            </Button>
          )
        }
      >
        <p className="text-xs text-zinc-400">
          {channels.data ? `${channelCountLabel(list.length)} tej bazy. ` : ''}
          Kanałami zarządza administrator. Wiadomość zawiera metadane powiadomienia i podpis HMAC-SHA256 w nagłówku
          X-DQM-Signature. Adres i sekret nie są pokazywane po zapisie.
        </p>
        {notice && (
          <InlineAlert tone="success" onDismiss={() => setNotice(null)}>
            {notice}
          </InlineAlert>
        )}
        {channels.error && channels.data && <InlineAlert tone="error">{channels.error.message}</InlineAlert>}
        {content}
        {form.kind !== 'closed' && (
          <section className="flex flex-col gap-3 border-t border-zinc-800 pt-4">
            <h3 ref={formHeadingRef} tabIndex={-1} className="text-sm font-semibold text-zinc-50 focus:outline-none">
              {form.kind === 'edit' ? `Edycja webhooka ${form.channel.url_label}` : 'Nowy webhook'}
            </h3>
            <ChannelForm
              key={formKey}
              databaseId={databaseId}
              channel={form.kind === 'edit' ? form.channel : null}
              onSaved={handleSaved}
              onCancel={() => closeForm()}
            />
          </section>
        )}
      </Card>
      <ConfirmDialog
        open={deleteTarget !== null}
        title="Usunąć webhook?"
        description={
          <>
            Webhook <span className="font-mono text-xs">{deleteTarget?.url_label}</span> zostanie usunięty razem z historią
            swoich dostaw. Powiadomienia w aplikacji pozostaną.
          </>
        }
        confirmLabel="Usuń webhook"
        onConfirm={handleDelete}
        error={deleteError}
        onCancel={() => {
          setDeleteTarget(null)
          setDeleteError(null)
        }}
      />
    </div>
  )
}
