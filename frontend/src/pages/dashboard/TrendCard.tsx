import type { DqsSnapshot } from '../../api/types'
import { TrendChart } from '../../components/charts/TrendChart'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/EmptyState'
import { SegmentedControl } from '../../components/ui/SegmentedControl'
import type { Resource } from '../../hooks/useResource'
import { TREND_RANGES, trendDomainMin, trendPoints, type TrendRange } from '../../lib/dashboard'
import { ResourceView } from './ResourceView'

const RANGE_OPTIONS = TREND_RANGES.map((range) => ({ value: String(range), label: `${range} dni` }))

interface TrendCardProps {
  trend: Resource<DqsSnapshot[]>
  range: TrendRange
  onRangeChange: (range: TrendRange) => void
  threshold: number | null
}

export function TrendCard({ trend, range, onRangeChange, threshold }: TrendCardProps) {
  return (
    <Card
      className="lg:col-span-2"
      title="Trend DQS"
      actions={
        <SegmentedControl
          label="Zakres trendu"
          size="sm"
          options={RANGE_OPTIONS}
          value={String(range)}
          onChange={(value) => onRangeChange(Number(value) as TrendRange)}
        />
      }
    >
      <ResourceView resource={trend} skeletonClassName="h-64 w-full">
        {(snapshots) =>
          snapshots.length === 0 ? (
            <EmptyState
              title="Brak migawek DQS w wybranym zakresie."
              description="Migawka powstaje po każdym zakończonym wykonaniu reguły."
            />
          ) : (
            <TrendChart
              points={trendPoints(snapshots, threshold)}
              threshold={threshold}
              domainMin={trendDomainMin(snapshots, threshold)}
              hourly={range === 7}
            />
          )
        }
      </ResourceView>
    </Card>
  )
}
