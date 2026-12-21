import type { QualityGroup, QualityLevel } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { DataTable, type DataTableColumn } from '../../components/ui/DataTable'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { SegmentedControl } from '../../components/ui/SegmentedControl'
import type { Resource } from '../../hooks/useResource'
import { isBelowThreshold } from '../../lib/dashboard'
import { formatInt, formatPercent } from '../../lib/format'
import { ResourceView } from './ResourceView'

const LEVEL_OPTIONS: { value: QualityLevel; label: string }[] = [
  { value: 'table', label: 'Tabele' },
  { value: 'column', label: 'Kolumny' },
]

function groupName(group: QualityGroup): string {
  return group.target_column ? `${group.target_table}.${group.target_column}` : group.target_table
}

interface QualityCardProps {
  quality: Resource<QualityGroup[]>
  level: QualityLevel
  onLevelChange: (level: QualityLevel) => void
  threshold: number | null
}

export function QualityCard({ quality, level, onLevelChange, threshold }: QualityCardProps) {
  const columns: DataTableColumn<QualityGroup>[] = [
    {
      key: 'name',
      header: level === 'column' ? 'Kolumna' : 'Tabela',
      className: 'font-mono text-xs break-all text-zinc-300',
      render: groupName,
    },
    {
      key: 'score',
      header: 'Wynik',
      render: (group) => {
        const below = isBelowThreshold(group.score, threshold)
        return (
          <div className="flex items-center gap-3">
            <span className={`w-14 font-semibold ${below ? 'text-orange-300' : 'text-zinc-50'}`}>
              {formatPercent(group.score)}
            </span>
            <div className="w-24">
              <ProgressBar
                value={group.score}
                size="xs"
                tone={below ? 'warning' : 'accent'}
                label={`${groupName(group)}: ${formatPercent(group.score)}`}
              />
            </div>
          </div>
        )
      },
    },
    {
      key: 'rules',
      header: 'Reguły',
      className: 'whitespace-nowrap',
      render: (group) => `${formatInt(group.rules_scored)} / ${formatInt(group.rules_total)}`,
    },
    {
      key: 'failed',
      header: 'Nieudane',
      render: (group) => (
        <span className={group.failed_rules > 0 ? 'text-orange-300' : ''}>{formatInt(group.failed_rules)}</span>
      ),
    },
    {
      key: 'anomalies',
      header: 'Anomalie',
      render: (group) => formatInt(group.anomaly_count),
    },
  ]

  return (
    <Card
      className="xl:col-span-2"
      title="Wyniki per tabela"
      actions={
        <SegmentedControl
          label="Poziom wyników"
          size="sm"
          options={LEVEL_OPTIONS}
          value={level}
          onChange={onLevelChange}
        />
      }
    >
      <ResourceView resource={quality} skeletonClassName="h-40 w-full">
        {(groups) => (
          <DataTable
            caption={level === 'column' ? 'Wyniki jakości per kolumna' : 'Wyniki jakości per tabela'}
            columns={columns}
            rows={groups}
            rowKey={groupName}
            empty="Brak reguł z wynikiem."
          />
        )}
      </ResourceView>
    </Card>
  )
}
