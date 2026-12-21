import { Link, useSearchParams } from 'react-router-dom'
import { getDashboard, getDqsTrend, getQuality, listExecutions } from '../api/dashboard'
import { listNotifications } from '../api/notifications'
import { listRules } from '../api/rules'
import type { Connection, QualityLevel } from '../api/types'
import { PageHeader } from '../components/layout/PageHeader'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { Skeleton } from '../components/ui/Skeleton'
import { useConnections } from '../context/useConnections'
import { useResource } from '../hooks/useResource'
import { DEFAULT_TREND_RANGE, parseTrendRange, trendQuery, type TrendRange } from '../lib/dashboard'
import { formatDateTime } from '../lib/dates'
import { AttentionCard } from './dashboard/AttentionCard'
import { CategoriesCard } from './dashboard/CategoriesCard'
import { DimensionCards, SummaryCards, UNREAD_LIMIT } from './dashboard/KpiCards'
import { QualityCard } from './dashboard/QualityCard'
import { RecentExecutionsCard } from './dashboard/RecentExecutionsCard'
import { TrendCard } from './dashboard/TrendCard'

const TITLE = 'Dashboard jakości danych'
const RECENT_EXECUTIONS = 5

export function DashboardPage() {
  const { selected, loading, error, connections, reload } = useConnections()

  if (selected) {
    return <SourceDashboard key={selected.id} connection={selected} />
  }

  let content
  if (loading) {
    content = <Skeleton className="h-40 w-full" />
  } else if (error && connections.length === 0) {
    content = <ErrorState message={error.message} onRetry={reload} />
  } else {
    content = (
      <EmptyState
        title="Brak źródeł danych"
        description="Dashboard pokazuje jakość wybranej bazy danych."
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

function SourceDashboard({ connection }: { connection: Connection }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const range = parseTrendRange(searchParams.get('range'))
  const level: QualityLevel = searchParams.get('level') === 'column' ? 'column' : 'table'
  const threshold = connection.dqs_alert_threshold

  const summary = useResource((signal) => getDashboard(connection.id, signal), [connection.id])
  const trend = useResource(
    (signal) => getDqsTrend(connection.id, trendQuery(range, new Date()), signal),
    [connection.id, range],
  )
  const quality = useResource((signal) => getQuality(connection.id, level, signal), [connection.id, level])
  const rules = useResource((signal) => listRules(connection.id, signal), [connection.id])
  const recent = useResource(
    (signal) => listExecutions(connection.id, { limit: RECENT_EXECUTIONS }, signal),
    [connection.id],
  )
  const unread = useResource(
    (signal) => listNotifications({ database_id: connection.id, unread: true, limit: UNREAD_LIMIT }, signal),
    [connection.id],
  )

  const resources = [summary, trend, quality, rules, recent, unread]
  const refreshing = resources.some((resource) => resource.loading)

  function setParam(name: string, value: string | null) {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value === null) {
          next.delete(name)
        } else {
          next.set(name, value)
        }
        return next
      },
      { replace: true },
    )
  }

  const header = (
    <PageHeader
      context={
        <>
          {connection.name} · <span className="font-mono text-xs">{connection.connection_uri}</span>
        </>
      }
      title={TITLE}
      actions={
        <>
          {summary.data && (
            <span className="text-[13px] text-zinc-400">
              Ostatnie wykonanie: {formatDateTime(summary.data.last_execution_time)}
            </span>
          )}
          <Button onClick={() => resources.forEach((resource) => resource.reload())} disabled={refreshing}>
            {refreshing ? 'Odświeżanie…' : 'Odśwież'}
          </Button>
        </>
      }
    />
  )

  // A source without any result yet: one hint instead of a wall of empty cards.
  if (summary.data && summary.data.dqs === null && summary.data.last_execution_time === null) {
    return (
      <>
        {header}
        <Card>
          <EmptyState
            title="Brak wyników dla tego źródła"
            description="Dashboard wypełni się po pierwszym wykonaniu reguły. Zdefiniuj reguły i uruchom je w katalogu."
            action={
              <Link to="/rules" className="text-[13px] text-sky-300 underline-offset-2 hover:underline">
                Otwórz katalog reguł
              </Link>
            }
          />
        </Card>
      </>
    )
  }

  return (
    <>
      {header}
      <SummaryCards summary={summary} unread={unread} threshold={threshold} />
      <DimensionCards summary={summary} rules={rules.data} threshold={threshold} />
      <div className="grid items-stretch gap-4 lg:grid-cols-3">
        <TrendCard
          trend={trend}
          range={range}
          onRangeChange={(next: TrendRange) => setParam('range', next === DEFAULT_TREND_RANGE ? null : String(next))}
          threshold={threshold}
        />
        <CategoriesCard summary={summary} />
      </div>
      <div className="grid items-stretch gap-4 lg:grid-cols-3">
        <QualityCard
          quality={quality}
          level={level}
          onLevelChange={(next) => setParam('level', next === 'table' ? null : next)}
          threshold={threshold}
        />
        <AttentionCard rules={rules} />
      </div>
      <RecentExecutionsCard executions={recent} />
    </>
  )
}
