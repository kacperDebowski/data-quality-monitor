import type { Ref } from 'react'
import { Link } from 'react-router-dom'
import type { ProfilingResult } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { formatInt } from '../../lib/format'
import { distributionRows, newRulePath, remainingValues } from '../../lib/profiling'
import { pluralPl } from '../../lib/plural'
import { displayTable } from '../../lib/rules'

interface DistributionPanelProps {
  result: ProfilingResult
  /** Focused when the panel is brought into view. */
  headingRef?: Ref<HTMLHeadingElement>
}

export function DistributionPanel({ result, headingRef }: DistributionPanelProps) {
  const rows = distributionRows(result)
  const remaining = remainingValues(result)
  const name = `${displayTable(result.target_table)}.${result.target_column}`

  return (
    <Card>
      <div className="flex flex-col gap-1">
        <span className="text-xs text-zinc-400">Rozkład wartości · 10 najczęstszych</span>
        <h2 ref={headingRef} tabIndex={-1} className="font-mono text-[15px] font-semibold break-all text-zinc-50 focus:outline-none">
          {name}
        </h2>
      </div>
      {rows.length === 0 ? (
        <p className="text-[13px] text-zinc-400">Brak wartości innych niż NULL.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {rows.map((row) => (
            <li key={row.value} className="grid grid-cols-[minmax(0,1fr)_96px_auto] items-center gap-3 text-[13px]">
              <span className="truncate text-zinc-200" title={row.value}>
                {row.value}
              </span>
              <ProgressBar value={row.share} size="sm" label={`${row.value}: ${formatInt(row.count)}`} />
              <span className="text-right text-zinc-50 tabular-nums">{formatInt(row.count)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-zinc-800 pt-3 text-xs text-zinc-400">
        <span>NULL: {formatInt(result.null_count)}</span>
        {remaining.values > 0 && (
          <span>
            Pozostałe {pluralPl(remaining.values, 'wartość', 'wartości', 'wartości')}: {formatInt(remaining.records)}
          </span>
        )}
      </div>
      <Link
        to={newRulePath(result.target_table, result.target_column)}
        className="text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200"
      >
        Utwórz regułę dla tej kolumny {'\u2192'}
      </Link>
    </Card>
  )
}
