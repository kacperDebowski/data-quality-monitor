import type { Dashboard } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { ProgressBar } from '../../components/ui/ProgressBar'
import type { Resource } from '../../hooks/useResource'
import { categoryRows } from '../../lib/dashboard'
import { formatInt } from '../../lib/format'
import { pluralPl } from '../../lib/plural'
import { ResourceView } from './ResourceView'

export function CategoriesCard({ summary }: { summary: Resource<Dashboard> }) {
  const rows = summary.data ? categoryRows(summary.data.anomalies_by_category) : []
  const total = rows.reduce((sum, row) => sum + row.count, 0)
  return (
    <Card
      title="Kategorie błędów"
      actions={
        summary.data && <span className="text-xs text-zinc-400">{pluralPl(total, 'anomalia', 'anomalie', 'anomalii')}</span>
      }
    >
      <ResourceView resource={summary} skeletonClassName="h-48 w-full">
        {() =>
          rows.length === 0 ? (
            <p className="text-[13px] text-zinc-400">Brak anomalii w ostatnich wynikach.</p>
          ) : (
            <ul className="flex flex-col gap-4">
              {rows.map((row) => (
                <li key={row.key} className="flex flex-col gap-1.5">
                  <div className="flex items-baseline justify-between gap-3 text-[13px]">
                    <span className="text-zinc-200">
                      {row.label} <span className="font-mono text-xs text-zinc-400">{row.code}</span>
                    </span>
                    <span className="font-semibold text-zinc-50 tabular-nums">{formatInt(row.count)}</span>
                  </div>
                  <ProgressBar value={row.share} size="xs" label={`${row.label}: ${formatInt(row.count)}`} />
                </li>
              ))}
            </ul>
          )
        }
      </ResourceView>
    </Card>
  )
}
