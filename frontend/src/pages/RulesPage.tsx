import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { listRules } from '../api/rules'
import { usePanelReveal } from '../hooks/useMediaQuery'
import { SIDE_PANEL_LAYOUTS } from '../lib/layout'
import type { Connection, Rule, RuleListItem } from '../api/types'
import { RULE_EDITORS, hasRole } from '../auth/permissions'
import { useAuth } from '../auth/useAuth'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { DataTable, type DataTableColumn } from '../components/ui/DataTable'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { InlineAlert } from '../components/ui/InlineAlert'
import { Select, type SelectOption } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useConnections } from '../context/useConnections'
import { useResource } from '../hooks/useResource'
import { formatInt, formatPercent } from '../lib/format'
import { DIMENSION_LABELS, codeLabel } from '../lib/labels'
import { pluralPl } from '../lib/plural'
import {
  DIMENSIONS,
  displayTable,
  filterRules,
  formatSchedule,
  formatThresholdWeight,
  lastResultTitle,
  parseRuleFilters,
  ruleControlCode,
  ruleTables,
  type ActivityFilter,
} from '../lib/rules'
import { RulePanel, type RulePrefill } from './rules/RuleForm'
import { RunRuleButton, type RunOutcome } from './rules/RunRuleButton'

const RUN_TIMEOUT_MESSAGE =
  'Zadanie zostało zakolejkowane, ale wynik nie pojawił się w ciągu 30 s. Sprawdź, czy worker Celery działa.'

const ALL = ''

const DIMENSION_FILTER_OPTIONS: SelectOption[] = DIMENSIONS.map((dimension) => ({
  value: dimension,
  label: DIMENSION_LABELS[dimension],
}))

const ACTIVITY_OPTIONS: SelectOption[] = [
  { value: 'active', label: 'Aktywne' },
  { value: 'inactive', label: 'Nieaktywne' },
  { value: 'all', label: 'Wszystkie' },
]

function rowElementId(ruleId: number): string {
  return `rule-${ruleId}`
}

/** Message above the table; one per rule and kind, so parallel runs do not hide each other. */
interface Notice {
  key: string
  message: string
}

export function RulesPage() {
  const { selected, loading, error, connections, reload } = useConnections()

  let content
  if (selected) {
    // A new source starts with a fresh catalog: filters stay in the address, local state resets.
    content = <RulesCatalog key={selected.id} connection={selected} />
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
          description="Reguły definiuje się dla wybranej bazy danych."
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
      <PageHeader context={selected?.name} title="Katalog reguł" />
      {content}
    </>
  )
}

function TableSkeleton() {
  return (
    <div className="flex flex-col gap-3" aria-busy="true">
      <span className="sr-only">Wczytywanie reguł…</span>
      {Array.from({ length: 5 }, (_, index) => (
        <Skeleton key={index} className="h-9 w-full" />
      ))}
    </div>
  )
}

function RulesCatalog({ connection }: { connection: Connection }) {
  const { user } = useAuth()
  const canEdit = hasRole(user, RULE_EDITORS)
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseRuleFilters(searchParams)
  const highlightId = Number(searchParams.get('highlight')) || null
  const [prefill] = useState<RulePrefill | null>(() =>
    searchParams.get('newRule') === '1'
      ? { table: searchParams.get('table') ?? '', column: searchParams.get('column') ?? '' }
      : null,
  )

  const rules = useResource((signal) => listRules(connection.id, signal), [connection.id])
  const [editingId, setEditingId] = useState<number | null>(null)
  const [notices, setNotices] = useState<Notice[]>([])
  const [announcement, setAnnouncement] = useState('')

  const allRules = rules.data ?? []
  const visibleRules = filterRules(allRules, filters)
  const editingRule = allRules.find((rule) => rule.id === editingId) ?? null
  const { headingRef: panelHeadingRef, requestReveal: revealPanel } = usePanelReveal(
    SIDE_PANEL_LAYOUTS.rules.minWidth,
    editingRule?.id ?? null,
  )

  const scrolledToRef = useRef<number | null>(null)
  useEffect(() => {
    if (highlightId === null || !rules.data || scrolledToRef.current === highlightId) {
      return
    }
    const target = rules.data.find((rule) => rule.id === highlightId)
    if (target && !target.is_active && filters.activity === 'active') {
      // A linked inactive rule would stay hidden by the default filter; show all rules instead.
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current)
          next.set('active', 'all')
          return next
        },
        { replace: true },
      )
      return
    }
    const row = document.getElementById(rowElementId(highlightId))
    if (row) {
      scrolledToRef.current = highlightId
      row.scrollIntoView({ block: 'center' })
    }
  }, [highlightId, rules.data, filters.activity, setSearchParams])

  function setFilter(name: 'table' | 'dimension' | 'active', value: string, defaultValue = ALL) {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value === defaultValue) {
          next.delete(name)
        } else {
          next.set(name, value)
        }
        return next
      },
      { replace: true },
    )
  }

  function showNotice(key: string, message: string) {
    setNotices((current) => [...current.filter((notice) => notice.key !== key), { key, message }])
  }

  function dismissNotice(key: string) {
    setNotices((current) => current.filter((notice) => notice.key !== key))
  }

  function handleRunOutcome(outcome: RunOutcome) {
    const noticeKey = `run-${outcome.rule.id}`
    const name = `„${outcome.rule.name}”`
    if (outcome.kind === 'done') {
      const { execution } = outcome
      const detail =
        execution.status === 'error'
          ? execution.error_message
          : `odsetek anomalii ${formatPercent(execution.anomaly_ratio, 2)}`
      setAnnouncement(`Reguła ${name}: wynik ${codeLabel(execution.status)}${detail ? `, ${detail}` : ''}.`)
      dismissNotice(noticeKey)
      rules.reload()
    } else if (outcome.kind === 'timeout') {
      showNotice(noticeKey, `Reguła ${name}: ${RUN_TIMEOUT_MESSAGE}`)
    } else {
      showNotice(noticeKey, `Reguła ${name}: ${outcome.message}`)
    }
  }

  function handleCreated(rule: Rule) {
    setAnnouncement(`Utworzono regułę „${rule.name}”.`)
    if (searchParams.has('newRule')) {
      // The prefill from profiling is used up; the table filter stays.
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current)
          next.delete('newRule')
          next.delete('column')
          return next
        },
        { replace: true },
      )
    }
    rules.reload()
  }

  function handleSaved(rule: Rule) {
    setEditingId(null)
    setAnnouncement(`Zapisano zmiany reguły „${rule.name}”.`)
    rules.reload()
  }

  function handleMissing(rule: Rule) {
    setEditingId(null)
    showNotice(`missing-${rule.id}`, `Reguła „${rule.name}” już nie istnieje.`)
    rules.reload()
  }

  function handleDeleted(rule: Rule) {
    setEditingId(null)
    setAnnouncement(`Usunięto regułę „${rule.name}”.`)
    rules.reload()
  }

  const tableOptions: SelectOption[] = ruleTables(allRules).map((table) => ({ value: table, label: displayTable(table) }))
  if (filters.table && !tableOptions.some((option) => option.value === filters.table)) {
    tableOptions.push({ value: filters.table, label: displayTable(filters.table) })
  }

  const columns: DataTableColumn<RuleListItem>[] = [
    {
      key: 'name',
      header: 'Reguła',
      render: (rule) => (
        <div className="flex min-w-[120px] flex-col gap-0.5">
          {canEdit ? (
            <button
              type="button"
              onClick={() => {
                setEditingId(rule.id)
                revealPanel(rule.id)
              }}
              className="cursor-pointer text-left text-zinc-50 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400"
              aria-label={`Edytuj regułę „${rule.name}”`}
            >
              {rule.name}
            </button>
          ) : (
            <span className="text-zinc-50">{rule.name}</span>
          )}
          {!rule.is_active && <span className="text-xs text-zinc-400">nieaktywna</span>}
        </div>
      ),
    },
    {
      key: 'target',
      header: 'Cel',
      render: (rule) => {
        const full = rule.target_column ? `${rule.target_table}.${rule.target_column}` : rule.target_table
        return (
          <div className="flex flex-col font-mono text-xs" title={full}>
            <span className="text-zinc-200">{displayTable(rule.target_table)}</span>
            {rule.target_column && <span className="text-zinc-400">.{rule.target_column}</span>}
          </div>
        )
      },
    },
    {
      key: 'control',
      header: 'Kontrola',
      className: 'font-mono text-xs whitespace-nowrap text-zinc-200',
      render: (rule) => ruleControlCode(rule),
    },
    {
      key: 'dimension',
      header: 'Wymiar',
      className: 'whitespace-nowrap',
      hideBelow: 'xl',
      render: (rule) => DIMENSION_LABELS[rule.dimension],
    },
    {
      key: 'threshold',
      header: 'Próg · waga',
      render: (rule) => formatThresholdWeight(rule.max_anomaly_ratio, rule.weight),
    },
    {
      key: 'schedule',
      header: 'Harmonogram',
      className: 'whitespace-nowrap',
      render: (rule) => formatSchedule(rule.interval_minutes),
    },
    {
      key: 'result',
      header: 'Ostatni wynik',
      render: (rule) => (
        <StatusBadge status={rule.last_execution?.status} title={lastResultTitle(rule.last_execution)} />
      ),
    },
  ]
  if (canEdit) {
    columns.push({
      key: 'run',
      header: <span className="sr-only">Akcje</span>,
      align: 'right',
      render: (rule) => <RunRuleButton rule={rule} onOutcome={handleRunOutcome} />,
    })
  }

  let tableContent
  if (rules.loading && !rules.data) {
    tableContent = <TableSkeleton />
  } else if (rules.error && !rules.data) {
    tableContent = <ErrorState message={rules.error.message} onRetry={rules.reload} />
  } else if (allRules.length === 0) {
    tableContent = (
      <EmptyState
        title="Brak reguł dla tego źródła."
        description={canEdit ? 'Utwórz pierwszą regułę w panelu „Nowa reguła”.' : undefined}
      />
    )
  } else {
    tableContent = (
      <DataTable
        caption={`Reguły źródła ${connection.name}`}
        columns={columns}
        rows={visibleRules}
        rowKey={(rule) => rule.id}
        rowId={(rule) => rowElementId(rule.id)}
        selectedKey={editingId}
        rowClassName={(rule) =>
          `${rule.id === highlightId ? 'bg-sky-400/10' : ''} ${rule.is_active ? '' : 'text-zinc-400'}`
        }
        empty="Brak reguł spełniających filtry."
        compact
      />
    )
  }

  return (
    <div
      className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${canEdit ? SIDE_PANEL_LAYOUTS.rules.gridClass : ''}`}
    >
      <Card className="min-w-0">
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-full sm:w-52">
            <Select
              label="Tabela"
              options={tableOptions}
              placeholder="Wszystkie"
              value={filters.table ?? ALL}
              onChange={(event) => setFilter('table', event.target.value)}
            />
          </div>
          <div className="w-full sm:w-44">
            <Select
              label="Wymiar"
              options={DIMENSION_FILTER_OPTIONS}
              placeholder="Wszystkie"
              value={filters.dimension ?? ALL}
              onChange={(event) => setFilter('dimension', event.target.value)}
            />
          </div>
          <div className="w-full sm:w-40">
            <Select
              label="Aktywność"
              options={ACTIVITY_OPTIONS}
              value={filters.activity}
              onChange={(event) => setFilter('active', event.target.value as ActivityFilter, 'active')}
            />
          </div>
          {rules.data && (
            <span className="ml-auto pb-2.5 text-xs text-zinc-400 tabular-nums">
              {formatInt(visibleRules.length)} z {pluralPl(allRules.length, 'reguły', 'reguł', 'reguł')}
            </span>
          )}
        </div>
        {notices.map((notice) => (
          <InlineAlert key={notice.key} tone="error" onDismiss={() => dismissNotice(notice.key)}>
            {notice.message}
          </InlineAlert>
        ))}
        {rules.error && rules.data && <InlineAlert tone="error">{rules.error.message}</InlineAlert>}
        {tableContent}
        <p className="text-xs text-zinc-400">
          Uruchomienie zwraca status queued; wynik pojawia się w historii po zakończeniu zadania Celery. Edycja reguły
          zmienia tylko nazwę, opis, wymiar, próg, wagę, interwał i aktywność.
        </p>
        <p aria-live="polite" className="sr-only">
          {announcement}
        </p>
      </Card>
      {canEdit && (
        <RulePanel
          connectionId={connection.id}
          editingRule={editingRule}
          prefill={prefill}
          onCreated={handleCreated}
          onSaved={handleSaved}
          onDeleted={handleDeleted}
          onMissing={handleMissing}
          onCloseEdit={() => setEditingId(null)}
          editHeadingRef={panelHeadingRef}
        />
      )}
    </div>
  )
}
