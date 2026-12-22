import { useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { getSourceSchema } from '../api/connections'
import { usePanelReveal } from '../hooks/useMediaQuery'
import { SIDE_PANEL_LAYOUTS } from '../lib/layout'
import { getProfiling, requestProfiling, type ProfilingQuery } from '../api/profiling'
import type { Connection, ProfilingResult } from '../api/types'
import { PageHeader } from '../components/layout/PageHeader'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { DataTable, type DataTableColumn } from '../components/ui/DataTable'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { InlineAlert } from '../components/ui/InlineAlert'
import { ProgressBar } from '../components/ui/ProgressBar'
import { Select, type SelectOption } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { useConnections } from '../context/useConnections'
import { usePolling } from '../hooks/usePolling'
import { useResource } from '../hooks/useResource'
import { formatDateTime } from '../lib/dates'
import { normalizeError } from '../lib/errors'
import { EMPTY_VALUE, formatInt, formatPercent } from '../lib/format'
import {
  formatSeconds,
  isHighNullShare,
  isNewerProfile,
  latestProfile,
  latestProfiledAt,
  nullShare,
  shortTaskId,
} from '../lib/profiling'
import { DistributionPanel } from './profiling/DistributionPanel'

const TITLE = 'Profilowanie danych'
const POLL_INTERVAL_MS = 3000
const POLL_TIMEOUT_MS = 60000
const TIMEOUT_MESSAGE = 'Profilowanie nie zakończyło się w ciągu 60 s. Sprawdź, czy worker Celery działa.'
const ALL_COLUMNS = ''

export function ProfilingPage() {
  const { selected, loading, error, connections, reload } = useConnections()

  if (selected) {
    return <SourceProfiling key={selected.id} connection={selected} />
  }

  let content
  if (loading) {
    content = <Skeleton className="h-24 w-full" />
  } else if (error && connections.length === 0) {
    content = <ErrorState message={error.message} onRetry={reload} />
  } else {
    content = (
      <EmptyState
        title="Brak źródeł danych"
        description="Profilowanie dotyczy wybranej bazy danych."
        action={
          <Link to="/connections" className="text-[13px] text-sky-300 underline-offset-2 hover:underline">
            Przejdź do baz danych
          </Link>
        }
      />
    )
  }
  return (
    <>
      <PageHeader title={TITLE} />
      <Card>{content}</Card>
    </>
  )
}

/** Target and pre-request state of the queued run, read by the polling check. */
interface ProfilingRun extends ProfilingQuery {
  baseline: number
}

function CellText({ value }: { value: string | null }) {
  if (value === null) {
    return <>{EMPTY_VALUE}</>
  }
  return (
    <span className="block max-w-[150px] truncate font-mono text-xs" title={value}>
      {value}
    </span>
  )
}

function SourceProfiling({ connection }: { connection: Connection }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const schema = useResource((signal) => getSourceSchema(connection.id, signal), [connection.id])
  const tables = schema.data?.tables ?? []
  const table = searchParams.get('table') || tables[0]?.qualified_name || ''
  const column = searchParams.get('column') ?? ALL_COLUMNS
  const selectedColumn = searchParams.get('selected')
  const tableSchema = tables.find((item) => item.qualified_name === table)

  const results = useResource<ProfilingResult[] | null>(
    (signal) => (table ? getProfiling(connection.id, { table }, signal) : Promise.resolve(null)),
    [connection.id, table],
  )

  const [starting, setStarting] = useState(false)
  const [queuedTask, setQueuedTask] = useState<string | null>(null)
  const [alert, setAlert] = useState<string | null>(null)
  const [announcement, setAnnouncement] = useState('')
  const runRef = useRef<ProfilingRun | null>(null)

  const polling = usePolling<ProfilingResult[]>({
    check: async (signal) => {
      const run = runRef.current
      if (!run) {
        return null
      }
      const latest = await getProfiling(connection.id, { table: run.table, column: run.column }, signal)
      return isNewerProfile(latest, run.baseline) ? latest : null
    },
    intervalMs: POLL_INTERVAL_MS,
    timeoutMs: POLL_TIMEOUT_MS,
    onDone: () => {
      setQueuedTask(null)
      setAnnouncement('Profilowanie zakończone, wyniki odświeżone.')
      results.reload()
    },
    onTimeout: () => {
      setQueuedTask(null)
      setAlert(TIMEOUT_MESSAGE)
    },
    onError: (error) => {
      setQueuedTask(null)
      setAlert(error.message)
    },
  })

  function updateParams(changes: Record<string, string | null>) {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [name, value] of Object.entries(changes)) {
          if (value === null || value === '') {
            next.delete(name)
          } else {
            next.set(name, value)
          }
        }
        return next
      },
      { replace: true },
    )
  }

  async function handleProfile() {
    const target: ProfilingQuery = { table, column: column || undefined }
    setAlert(null)
    setAnnouncement('')
    setStarting(true)
    try {
      // The baseline is the server's newest profiled_at for the same target, read just before queuing.
      const before = await getProfiling(connection.id, target)
      runRef.current = { ...target, baseline: latestProfiledAt(before) }
      const queued = await requestProfiling(connection.id, { table, column: column || null })
      setQueuedTask(queued.task_id)
      polling.start()
    } catch (error) {
      setAlert(normalizeError(error).message)
    } finally {
      setStarting(false)
    }
  }

  const busy = starting || polling.status === 'polling'
  const latest = results.data ? latestProfile(results.data) : null
  const dataTypes = new Map((tableSchema?.columns ?? []).map((item) => [item.name, item.data_type]))
  const selectedResult = results.data?.find((result) => result.target_column === selectedColumn) ?? null
  const { headingRef: panelHeadingRef, requestReveal: revealPanel } = usePanelReveal(
    SIDE_PANEL_LAYOUTS.profiling.minWidth,
    selectedResult?.target_column ?? null,
  )

  const tableOptions: SelectOption[] = tables.map((item) => ({ value: item.qualified_name, label: item.qualified_name }))
  if (table && !tableOptions.some((option) => option.value === table)) {
    tableOptions.push({ value: table, label: table })
  }
  const columnOptions: SelectOption[] = (tableSchema?.columns ?? []).map((item) => ({
    value: item.name,
    label: `${item.name} · ${item.data_type}`,
  }))

  const columns: DataTableColumn<ProfilingResult>[] = [
    {
      key: 'column',
      header: 'Kolumna',
      className: 'font-mono text-xs text-zinc-50',
      render: (result) => result.target_column,
    },
    {
      key: 'type',
      header: 'Typ',
      className: 'font-mono text-xs text-zinc-400',
      render: (result) => dataTypes.get(result.target_column) ?? EMPTY_VALUE,
    },
    {
      key: 'rows',
      header: 'Wiersze',
      render: (result) => formatInt(result.row_count),
    },
    {
      key: 'nulls',
      header: 'Wartości NULL',
      render: (result) => {
        const share = nullShare(result)
        const high = isHighNullShare(share)
        return (
          <div className="flex items-center gap-2.5" title={`NULL: ${formatInt(result.null_count)}`}>
            <span className={`w-14 ${high ? 'text-orange-300' : ''}`}>{formatPercent(share, 2)}</span>
            <div className="w-16">
              <ProgressBar
                value={share}
                size="xs"
                tone={high ? 'warning' : 'accent'}
                label={`Wartości NULL ${formatPercent(share, 2)}`}
              />
            </div>
          </div>
        )
      },
    },
    {
      key: 'distinct',
      header: 'Unikalne',
      render: (result) => formatInt(result.distinct_count),
    },
    {
      key: 'min',
      header: 'Minimum',
      render: (result) => <CellText value={result.min_value} />,
    },
    {
      key: 'max',
      header: 'Maksimum',
      render: (result) => <CellText value={result.max_value} />,
    },
  ]

  let resultsContent
  if (schema.error && !schema.data) {
    resultsContent = <ErrorState message={schema.error.message} onRetry={schema.reload} />
  } else if (!table || (results.loading && !results.data)) {
    resultsContent = <Skeleton className="h-48 w-full" />
  } else if (results.error && !results.data) {
    resultsContent = <ErrorState message={results.error.message} onRetry={results.reload} />
  } else if (!results.data || results.data.length === 0) {
    resultsContent = <EmptyState title="Ta tabela nie była jeszcze profilowana. Wybierz „Profiluj”." />
  } else {
    resultsContent = (
      <DataTable
        caption={`Wyniki profilowania tabeli ${table}`}
        columns={columns}
        rows={results.data}
        rowKey={(result) => result.target_column}
        onRowClick={(result) => {
          updateParams({ selected: result.target_column })
          revealPanel(result.target_column)
        }}
        selectedKey={selectedResult?.target_column ?? null}
        compact
      />
    )
  }

  return (
    <>
      <PageHeader context={`${connection.name} · dostęp: STEWARD, ADMIN`} title={TITLE} />
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-full sm:w-60">
            <Select
              label="Tabela"
              options={tableOptions}
              placeholder={schema.loading && !schema.data ? 'Wczytywanie schematu…' : undefined}
              disabled={!schema.data || busy}
              value={table}
              onChange={(event) => updateParams({ table: event.target.value, column: null, selected: null })}
            />
          </div>
          <div className="w-full sm:w-48">
            <Select
              label="Kolumna"
              options={columnOptions}
              placeholder="Wszystkie kolumny"
              disabled={!tableSchema || busy}
              value={column}
              onChange={(event) => updateParams({ column: event.target.value })}
            />
          </div>
          <Button variant="primary" onClick={handleProfile} disabled={!table || busy}>
            Profiluj
          </Button>
          {queuedTask && (
            <span className="flex min-h-10 items-center gap-2 text-[13px] text-zinc-200">
              <span aria-hidden="true" className="size-2 rounded-full bg-sky-400" />
              W kolejce · <span className="font-mono text-xs text-zinc-400">task {shortTaskId(queuedTask)}</span> ·
              odświeżanie co 3 s
            </span>
          )}
          {starting && !queuedTask && <span className="flex min-h-10 items-center text-[13px] text-zinc-400">Zlecanie…</span>}
          {latest && (
            <span className="ml-auto flex min-h-10 items-center text-xs text-zinc-400">
              Ostatni profil: {formatDateTime(latest.profiled_at)} · {formatSeconds(latest.duration_ms)}
            </span>
          )}
        </div>
        {alert && (
          <InlineAlert tone="error" onDismiss={() => setAlert(null)}>
            {alert}
          </InlineAlert>
        )}
        <p aria-live="polite" className="sr-only">
          {queuedTask ? `Profilowanie w kolejce, task ${shortTaskId(queuedTask)}.` : announcement}
        </p>
      </Card>
      <div className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${SIDE_PANEL_LAYOUTS.profiling.gridClass}`}>
        <Card className="min-w-0">{resultsContent}</Card>
        <div className={SIDE_PANEL_LAYOUTS.profiling.stickyClass}>
          {selectedResult ? (
            <DistributionPanel result={selectedResult} headingRef={panelHeadingRef} />
          ) : (
            <Card>
              <EmptyState
                title="Rozkład wartości"
                description="Wybierz kolumnę z tabeli, aby zobaczyć 10 najczęstszych wartości."
              />
            </Card>
          )}
        </div>
      </div>
    </>
  )
}
