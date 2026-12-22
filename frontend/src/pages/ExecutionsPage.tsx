import { Link, useSearchParams } from 'react-router-dom'
import { listExecutions } from '../api/dashboard'
import { listRules } from '../api/rules'
import { usePanelReveal } from '../hooks/useMediaQuery'
import { SIDE_PANEL_LAYOUTS } from '../lib/layout'
import type { Connection, ExecutionLogEntry, ExecutionLogResponse, ExecutionStatus, Rule } from '../api/types'
import { PageHeader } from '../components/layout/PageHeader'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { DataTable, type DataTableColumn } from '../components/ui/DataTable'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { InlineAlert } from '../components/ui/InlineAlert'
import { Input } from '../components/ui/Input'
import { Select, type SelectOption } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { StatusBadge } from '../components/ui/StatusBadge'
import { Tag } from '../components/ui/Tag'
import { useConnections } from '../context/useConnections'
import { useResource } from '../hooks/useResource'
import { formatDate, formatTime } from '../lib/dates'
import {
  EXECUTIONS_PAGE_SIZE,
  dateRangeError,
  dayEndIso,
  dayStartIso,
  executionTarget,
  pageRangeLabel,
  parseExecutionFilters,
} from '../lib/executions'
import { EMPTY_VALUE, formatDuration, formatInt, formatPercent, formatZ } from '../lib/format'
import { codeLabel } from '../lib/labels'
import { ExecutionDetails } from './executions/ExecutionDetails'

const STATUS_OPTIONS: SelectOption[] = (['success', 'failed', 'error'] as ExecutionStatus[]).map((status) => ({
  value: status,
  label: codeLabel(status),
}))

export function ExecutionsPage() {
  const { selected, loading, error, connections, reload } = useConnections()

  let content
  if (selected) {
    content = <ExecutionHistory key={selected.id} connection={selected} />
  } else if (loading) {
    content = (
      <Card>
        <TableSkeleton />
      </Card>
    )
  } else if (error && connections.length === 0) {
    content = (
      <Card>
        <ErrorState message={error.message} onRetry={reload} />
      </Card>
    )
  } else {
    content = (
      <Card>
        <EmptyState
          title="Brak źródeł danych"
          description="Historia wykonań dotyczy wybranej bazy danych."
          action={
            <Link to="/connections" className="text-[13px] text-sky-300 underline-offset-2 hover:underline">
              Przejdź do baz danych
            </Link>
          }
        />
      </Card>
    )
  }

  return (
    <>
      <PageHeader context={selected?.name} title="Historia wykonań" />
      {content}
    </>
  )
}

function TableSkeleton() {
  return (
    <div className="flex flex-col gap-3" aria-busy="true">
      <span className="sr-only">Wczytywanie historii wykonań…</span>
      {Array.from({ length: 6 }, (_, index) => (
        <Skeleton key={index} className="h-10 w-full" />
      ))}
    </div>
  )
}

function ExecutionHistory({ connection }: { connection: Connection }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseExecutionFilters(searchParams)
  const rangeError = dateRangeError(filters.from, filters.to)

  const executions = useResource<ExecutionLogResponse | null>(
    (signal) =>
      rangeError
        ? Promise.resolve(null)
        : listExecutions(
            connection.id,
            {
              status: filters.status ?? undefined,
              rule_id: filters.ruleId ?? undefined,
              from: filters.from ? dayStartIso(filters.from) : undefined,
              to: filters.to ? dayEndIso(filters.to) : undefined,
              limit: EXECUTIONS_PAGE_SIZE,
              offset: (filters.page - 1) * EXECUTIONS_PAGE_SIZE,
            },
            signal,
          ),
    [connection.id, filters.status, filters.ruleId, filters.from, filters.to, filters.page, rangeError],
  )
  // Rule parameters complete foreign key targets, the rule filter tag and the threshold line.
  const rules = useResource((signal) => listRules(connection.id, signal), [connection.id])
  const rulesById = new Map<number, Rule>((rules.data ?? []).map((rule) => [rule.id, rule]))

  const items = executions.data?.items ?? []
  const total = executions.data?.total ?? 0
  const selectedEntry = items.find((item) => item.id === filters.executionId) ?? null
  const { headingRef: panelHeadingRef, requestReveal: revealPanel } = usePanelReveal(
    SIDE_PANEL_LAYOUTS.executions.minWidth,
    selectedEntry?.id ?? null,
  )
  const filteredRule = filters.ruleId !== null ? rulesById.get(filters.ruleId) : undefined

  function updateParams(changes: Record<string, string | null>, resetPage: boolean) {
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
        if (resetPage) {
          // Another result set: the page and the selected execution no longer apply.
          next.delete('page')
          next.delete('execution')
        }
        return next
      },
      { replace: true },
    )
  }

  function goToPage(page: number) {
    updateParams({ page: page > 1 ? String(page) : null, execution: null }, false)
  }

  const columns: DataTableColumn<ExecutionLogEntry>[] = [
    {
      key: 'time',
      header: 'Czas',
      render: (entry) => (
        <div className="flex flex-col">
          <span className="font-mono text-xs text-zinc-200">{formatTime(entry.execution_time)}</span>
          <span className="text-xs text-zinc-400">{formatDate(entry.execution_time)}</span>
        </div>
      ),
    },
    {
      key: 'rule',
      header: 'Reguła i cel',
      render: (entry) => (
        <div className="flex min-w-[150px] flex-col gap-0.5">
          <span className="text-zinc-50">{entry.rule_name}</span>
          <span className="font-mono text-xs [overflow-wrap:anywhere] text-zinc-400">
            {executionTarget(entry, rulesById.get(entry.rule_id))}
          </span>
          {entry.status === 'error' && entry.error_message && (
            <span className="text-xs text-rose-300">{entry.error_message}</span>
          )}
        </div>
      ),
    },
    {
      key: 'trigger',
      header: 'Wyzwalacz',
      className: 'text-xs',
      render: (entry) => codeLabel(entry.trigger),
    },
    {
      key: 'status',
      header: 'Status',
      render: (entry) => <StatusBadge status={entry.status} />,
    },
    {
      key: 'anomalies',
      header: 'Anomalie',
      className: 'whitespace-nowrap',
      render: (entry) =>
        entry.anomaly_count === null
          ? EMPTY_VALUE
          : `${formatInt(entry.anomaly_count)} / ${formatInt(entry.rows_scanned)}`,
    },
    {
      key: 'ratio',
      header: 'Odsetek',
      className: 'whitespace-nowrap',
      render: (entry) => formatPercent(entry.anomaly_ratio, 2),
    },
    {
      key: 'zscore',
      header: <span className="whitespace-nowrap">z-score</span>,
      render: (entry) => (
        <div className="flex flex-col items-start gap-1">
          <span>{formatZ(entry.zscore)}</span>
          {entry.is_outlier && <Tag tone="accent">ODCHYLENIE</Tag>}
        </div>
      ),
    },
    {
      key: 'duration',
      header: 'Czas skanu',
      render: (entry) => formatDuration(entry.duration_ms),
    },
  ]

  let tableContent
  if (rangeError) {
    tableContent = <InlineAlert tone="error">{rangeError}</InlineAlert>
  } else if (executions.loading && !executions.data) {
    tableContent = <TableSkeleton />
  } else if (executions.error && !executions.data) {
    tableContent = <ErrorState message={executions.error.message} onRetry={executions.reload} />
  } else {
    tableContent = (
      <DataTable
        caption={`Historia wykonań źródła ${connection.name}`}
        columns={columns}
        rows={items}
        rowKey={(entry) => entry.id}
        onRowClick={(entry) => {
          updateParams({ execution: String(entry.id) }, false)
          revealPanel(entry.id)
        }}
        selectedKey={selectedEntry?.id ?? null}
        empty="Brak wykonań dla wybranych filtrów."
        compact
      />
    )
  }

  const hasPrevious = filters.page > 1
  const hasNext = filters.page * EXECUTIONS_PAGE_SIZE < total

  return (
    <div className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${SIDE_PANEL_LAYOUTS.executions.gridClass}`}>
      <Card className="min-w-0">
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-full sm:w-40">
            <Select
              label="Status"
              options={STATUS_OPTIONS}
              placeholder="Wszystkie"
              value={filters.status ?? ''}
              onChange={(event) => updateParams({ status: event.target.value }, true)}
            />
          </div>
          <div className="w-full sm:w-40">
            <Input
              label="Od"
              type="date"
              value={filters.from ?? ''}
              max={filters.to ?? undefined}
              onChange={(event) => updateParams({ from: event.target.value }, true)}
            />
          </div>
          <div className="w-full sm:w-40">
            <Input
              label="Do"
              type="date"
              value={filters.to ?? ''}
              min={filters.from ?? undefined}
              onChange={(event) => updateParams({ to: event.target.value }, true)}
            />
          </div>
          {executions.data && (
            <span className="ml-auto pb-2.5 text-xs text-zinc-400 tabular-nums">
              {pageRangeLabel(filters.page, EXECUTIONS_PAGE_SIZE, total)}
            </span>
          )}
        </div>
        {filters.ruleId !== null && (
          <div>
            <Tag variant="chip">
              Reguła: {filteredRule?.name ?? `#${filters.ruleId}`}
              <button
                type="button"
                onClick={() => updateParams({ rule_id: null }, true)}
                aria-label="Usuń filtr reguły"
                className="ml-1 cursor-pointer rounded px-1 text-zinc-400 hover:text-zinc-50 focus-visible:outline-2 focus-visible:outline-sky-400"
              >
                ×
              </button>
            </Tag>
          </div>
        )}
        {executions.error && executions.data && <InlineAlert tone="error">{executions.error.message}</InlineAlert>}
        {tableContent}
        <div className="flex justify-end gap-2">
          <Button onClick={() => goToPage(filters.page - 1)} disabled={!hasPrevious}>
            Poprzednie
          </Button>
          <Button onClick={() => goToPage(filters.page + 1)} disabled={!hasNext}>
            Następne
          </Button>
        </div>
      </Card>
      <div className={SIDE_PANEL_LAYOUTS.executions.stickyClass}>
        {selectedEntry ? (
          <ExecutionDetails
            key={selectedEntry.id}
            entry={selectedEntry}
            rule={rulesById.get(selectedEntry.rule_id) ?? null}
            onClose={() => updateParams({ execution: null }, false)}
            headingRef={panelHeadingRef}
          />
        ) : (
          <Card>
            <EmptyState
              title="Szczegóły wykonania"
              description="Wybierz wykonanie z tabeli, aby zobaczyć odsetek anomalii na tle poprzednich wykonań."
            />
          </Card>
        )}
      </div>
    </div>
  )
}
