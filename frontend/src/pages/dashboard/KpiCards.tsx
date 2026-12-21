import { Link } from 'react-router-dom'
import type { Dashboard, Dimension, RuleListItem } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { ErrorState } from '../../components/ui/ErrorState'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { Skeleton } from '../../components/ui/Skeleton'
import type { Resource } from '../../hooks/useResource'
import { useUnreadCount } from '../../hooks/useUnreadCount'
import {
  activeRulesByDimension,
  isBelowThreshold,
  scoredRulesCaption,
  statusSegments,
  type StatusSegmentKey,
} from '../../lib/dashboard'
import { formatInt, formatPercent } from '../../lib/format'
import { DIMENSION_LABELS, codeLabel } from '../../lib/labels'
import { pluralPl } from '../../lib/plural'
import { DIMENSIONS } from '../../lib/rules'
import { ResourceView } from './ResourceView'

const SEGMENT_CLASSES: Record<StatusSegmentKey, { bar: string; text: string }> = {
  success: { bar: 'bg-teal-400', text: 'text-teal-300' },
  failed: { bar: 'bg-orange-400', text: 'text-orange-300' },
  error: { bar: 'bg-rose-400', text: 'text-rose-300' },
  never_run: { bar: 'bg-zinc-600', text: 'text-zinc-400' },
}

/** Legend word after the count: "SUCCESS" or the matching form of "nieuruchomiona". */
function segmentName(key: StatusSegmentKey, count: number): string {
  if (key !== 'never_run') {
    return codeLabel(key)
  }
  return pluralPl(count, 'nieuruchomiona', 'nieuruchomione', 'nieuruchomionych').slice(formatInt(count).length + 1)
}

function segmentLabel(key: StatusSegmentKey, count: number): string {
  return `${formatInt(count)} ${segmentName(key, count)}`
}

function KpiLabel({ children }: { children: string }) {
  return <h2 className="text-[13px] font-medium text-zinc-300">{children}</h2>
}

const KPI_VALUE = 'text-[40px] leading-none font-semibold tracking-tight tabular-nums'

interface SummaryCardsProps {
  summary: Resource<Dashboard>
  threshold: number | null
}

export function SummaryCards({ summary, threshold }: SummaryCardsProps) {
  const unread = useUnreadCount()
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Card>
        <KpiLabel>Data Quality Score</KpiLabel>
        <ResourceView resource={summary} skeletonClassName="h-16 w-full">
          {(data) => {
            const below = isBelowThreshold(data.dqs, threshold)
            return (
              <div className="flex flex-col gap-3">
                <span className={`${KPI_VALUE} ${below ? 'text-orange-300' : 'text-zinc-50'}`}>
                  {formatPercent(data.dqs)}
                </span>
                <ProgressBar
                  value={data.dqs}
                  threshold={threshold}
                  tone={below ? 'warning' : 'accent'}
                  label={`Data Quality Score ${formatPercent(data.dqs)}`}
                />
                <span className="text-xs text-zinc-400">
                  {threshold === null ? 'Alert DQS wyłączony' : `Próg alertu: ${formatPercent(threshold)}`}
                </span>
              </div>
            )
          }}
        </ResourceView>
      </Card>

      <Card>
        <KpiLabel>Reguły z wynikiem</KpiLabel>
        <ResourceView resource={summary} skeletonClassName="h-16 w-full">
          {(data) => (
            <div className="flex flex-col gap-3">
              <span className={`${KPI_VALUE} text-zinc-50`}>
                {formatInt(data.rules_scored)}
                <span className="text-xl font-normal text-zinc-400"> / {formatInt(data.rules_total)}</span>
              </span>
              <span className="text-xs text-zinc-400">{scoredRulesCaption(data.status_counts)}</span>
            </div>
          )}
        </ResourceView>
      </Card>

      <Card>
        <KpiLabel>Status ostatnich wykonań</KpiLabel>
        <ResourceView resource={summary} skeletonClassName="h-16 w-full">
          {(data) => {
            const segments = statusSegments(data.status_counts)
            return (
              <div className="flex flex-col gap-3">
                <div
                  role="img"
                  aria-label={segments.map((segment) => segmentLabel(segment.key, segment.count)).join(', ')}
                  className="flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-zinc-800"
                >
                  {segments
                    .filter((segment) => segment.share > 0)
                    .map((segment) => (
                      <div
                        key={segment.key}
                        className={SEGMENT_CLASSES[segment.key].bar}
                        style={{ width: `${segment.share * 100}%` }}
                      />
                    ))}
                </div>
                <ul className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-zinc-200">
                  {segments.map((segment) => (
                    <li key={segment.key}>
                      <span className={`font-semibold ${SEGMENT_CLASSES[segment.key].text}`}>
                        {formatInt(segment.count)}
                      </span>{' '}
                      {segmentName(segment.key, segment.count)}
                    </li>
                  ))}
                </ul>
              </div>
            )
          }}
        </ResourceView>
      </Card>

      <Card>
        <KpiLabel>Nieprzeczytane powiadomienia</KpiLabel>
        {unread.label !== null ? (
          <div className="flex flex-col gap-3">
            <span className={`${KPI_VALUE} text-zinc-50`}>{unread.label}</span>
            <Link to="/notifications" className="text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200">
              Przejdź do powiadomień {'\u2192'}
            </Link>
          </div>
        ) : unread.error ? (
          <ErrorState message={unread.error.message} onRetry={unread.refresh} />
        ) : (
          <Skeleton className="h-16 w-full" />
        )}
      </Card>
    </div>
  )
}

interface DimensionCardsProps {
  summary: Resource<Dashboard>
  rules: RuleListItem[] | null
  threshold: number | null
}

export function DimensionCards({ summary, rules, threshold }: DimensionCardsProps) {
  const ruleCounts = rules ? activeRulesByDimension(rules) : null
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {DIMENSIONS.map((dimension: Dimension) => (
        <Card key={dimension}>
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="text-[13px] font-medium text-zinc-300">{DIMENSION_LABELS[dimension]}</h2>
            {ruleCounts && (
              <span className="text-xs text-zinc-400">{pluralPl(ruleCounts[dimension], 'reguła', 'reguły', 'reguł')}</span>
            )}
          </div>
          <ResourceView resource={summary} skeletonClassName="h-10 w-full">
            {(data) => {
              const score = data.dimension_scores[dimension] ?? null
              const below = isBelowThreshold(score, threshold)
              return (
                <div className="flex flex-col gap-3">
                  <span
                    className={`text-2xl font-semibold tabular-nums ${below ? 'text-orange-300' : 'text-zinc-50'}`}
                  >
                    {formatPercent(score)}
                  </span>
                  <ProgressBar
                    value={score}
                    tone={below ? 'warning' : 'accent'}
                    label={`${DIMENSION_LABELS[dimension]} ${formatPercent(score)}`}
                  />
                </div>
              )
            }}
          </ResourceView>
        </Card>
      ))}
    </div>
  )
}
