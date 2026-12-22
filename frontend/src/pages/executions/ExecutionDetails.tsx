import type { ReactNode, Ref } from 'react'
import { Link } from 'react-router-dom'
import { getRuleHistory } from '../../api/rules'
import type { Execution, ExecutionLogEntry, Rule } from '../../api/types'
import { ControlChart } from '../../components/charts/ControlChart'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState } from '../../components/ui/ErrorState'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Skeleton } from '../../components/ui/Skeleton'
import { Tag } from '../../components/ui/Tag'
import { useResource } from '../../hooks/useResource'
import { formatTime, parseApiDate } from '../../lib/dates'
import {
  BASELINE_MINIMUM,
  BASELINE_WINDOW,
  baselineStats,
  executionHeadline,
  formatPercentagePoints,
} from '../../lib/executions'
import { EMPTY_VALUE, formatPercent, formatZ } from '../../lib/format'

/** Twice the window, so that error executions and missing ratios still leave 20 usable ones. */
const HISTORY_LIMIT = BASELINE_WINDOW * 2

function Tile({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-zinc-800 bg-zinc-950/40 px-3 py-2.5">
      <span className="text-xs text-zinc-400">{label}</span>
      <span className="text-lg font-semibold text-zinc-50 tabular-nums">{children}</span>
    </div>
  )
}

interface ExecutionDetailsProps {
  entry: ExecutionLogEntry
  /** Rule of the execution, for the threshold line; null when the rule list is unavailable. */
  rule: Rule | null
  onClose: () => void
  /** Focused when the panel is brought into view. */
  headingRef?: Ref<HTMLHeadingElement>
}

export function ExecutionDetails({ entry, rule, onClose, headingRef }: ExecutionDetailsProps) {
  const isError = entry.status === 'error'
  const history = useResource<Execution[] | null>(
    (signal) =>
      isError
        ? Promise.resolve(null)
        : getRuleHistory(
            entry.rule_id,
            { to: parseApiDate(entry.execution_time).toISOString(), limit: HISTORY_LIMIT },
            signal,
          ),
    [entry.id, entry.rule_id, entry.execution_time, isError],
  )

  const stats = history.data ? baselineStats(history.data, entry) : null
  const stdDev = formatPercentagePoints(stats?.stdDev)

  let analysis: ReactNode
  if (isError) {
    analysis = <InlineAlert tone="error">{entry.error_message ?? 'Wykonanie zakończyło się błędem.'}</InlineAlert>
  } else {
    analysis = (
      <>
        <div className="grid grid-cols-2 gap-2.5">
          <Tile label="Odsetek anomalii">{formatPercent(entry.anomaly_ratio, 2)}</Tile>
          <Tile label="z-score">
            <span className={entry.is_outlier ? 'text-sky-300' : ''}>{formatZ(entry.zscore)}</span>
            {entry.is_outlier && (
              <Tag tone="accent" className="ml-2 align-middle">
                ODCHYLENIE
              </Tag>
            )}
          </Tile>
          <Tile label={stats?.enough ? `Średnia (${stats.values.length} wyk.)` : 'Średnia'}>
            {stats ? formatPercent(stats.mean, 2) : EMPTY_VALUE}
          </Tile>
          <Tile label="Odch. standardowe">{stdDev ?? EMPTY_VALUE}</Tile>
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="text-xs font-medium text-zinc-300">
            Odsetek anomalii: {BASELINE_WINDOW} poprzednich wykonań i bieżące
          </h3>
          {history.loading && !history.data ? (
            <Skeleton className="h-40 w-full" />
          ) : history.error ? (
            <ErrorState message={history.error.message} onRetry={history.reload} />
          ) : (
            stats &&
            entry.anomaly_ratio !== null && (
              <ControlChart previous={stats.values} current={entry.anomaly_ratio} threshold={rule?.max_anomaly_ratio ?? null} />
            )
          )}
          {stats && !stats.enough && (
            <p className="text-xs text-orange-300">Za mało historii (minimum {BASELINE_MINIMUM} wykonań).</p>
          )}
        </div>
        <p className="text-xs leading-relaxed text-zinc-400">
          Odchylenie, gdy z &gt; 3 względem {BASELINE_WINDOW} poprzednich wykonań bez statusu ERROR (minimum{' '}
          {BASELINE_MINIMUM}). Alarmuje tylko wzrost odsetka anomalii.
        </p>
      </>
    )
  }

  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <span className="text-xs text-zinc-400">Szczegóły wykonania · {formatTime(entry.execution_time)}</span>
          <h2 ref={headingRef} tabIndex={-1} className="text-[15px] font-semibold text-zinc-50 focus:outline-none">
            {entry.rule_name}
          </h2>
          <span className="font-mono text-xs [overflow-wrap:anywhere] text-zinc-400">{executionHeadline(entry)}</span>
        </div>
        <Button size="sm" onClick={onClose} aria-label="Zamknij szczegóły wykonania">
          Zamknij
        </Button>
      </div>
      {analysis}
      {entry.is_outlier && (
        <Link
          to={`/notifications?rule_id=${entry.rule_id}`}
          className="text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200"
        >
          Powiadomienie STATISTICAL_OUTLIER {'\u2192'}
        </Link>
      )}
    </Card>
  )
}
