import { Link } from 'react-router-dom'
import type { ExecutionLogEntry, ExecutionLogResponse } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { DataTable, type DataTableColumn } from '../../components/ui/DataTable'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { Resource } from '../../hooks/useResource'
import { formatTime } from '../../lib/dates'
import { EMPTY_VALUE, formatInt, formatPercent } from '../../lib/format'
import { codeLabel } from '../../lib/labels'
import { ResourceView } from './ResourceView'

const COLUMNS: DataTableColumn<ExecutionLogEntry>[] = [
  {
    key: 'time',
    header: 'Czas',
    className: 'font-mono text-xs text-zinc-200',
    render: (entry) => formatTime(entry.execution_time),
  },
  {
    key: 'rule',
    header: 'Reguła',
    className: 'text-zinc-50',
    render: (entry) => entry.rule_name,
  },
  {
    key: 'target',
    header: 'Cel',
    className: 'font-mono text-xs break-all text-zinc-300',
    render: (entry) => (entry.target_column ? `${entry.target_table}.${entry.target_column}` : entry.target_table),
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
      entry.anomaly_count === null ? EMPTY_VALUE : `${formatInt(entry.anomaly_count)} / ${formatInt(entry.rows_scanned)}`,
  },
  {
    key: 'ratio',
    header: 'Odsetek',
    render: (entry) => formatPercent(entry.anomaly_ratio, 2),
  },
]

export function RecentExecutionsCard({ executions }: { executions: Resource<ExecutionLogResponse> }) {
  return (
    <Card
      title="Ostatnie wykonania"
      actions={
        <Link to="/executions" className="text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200">
          Cała historia {'\u2192'}
        </Link>
      }
    >
      <ResourceView resource={executions} skeletonClassName="h-48 w-full">
        {(data) => (
          <DataTable
            caption="Ostatnie wykonania reguł"
            columns={COLUMNS}
            rows={data.items}
            rowKey={(entry) => entry.id}
            empty="Brak wykonań."
          />
        )}
      </ResourceView>
    </Card>
  )
}
