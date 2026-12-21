import { Area, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { TrendPoint } from '../../lib/dashboard'
import { formatDayMonth } from '../../lib/dates'
import { formatPercent } from '../../lib/format'

// Colors of the visual system (docs/FRONTEND.md 7).
const LINE_COLOR = '#38bdf8'
const ALERT_COLOR = '#fb923c'
const SURFACE_COLOR = '#18181b'
const GRID_COLOR = '#27272a'
const GUIDE_COLOR = '#71717a'
const TICK_COLOR = '#a1a1aa'

const timeFormat = new Intl.DateTimeFormat('pl-PL', { hour: '2-digit', minute: '2-digit' })

interface TrendChartProps {
  points: TrendPoint[]
  /** Source DQS alert threshold; null hides the line. */
  threshold: number | null
  /** Lower bound of the Y axis (the upper one is 100%). */
  domainMin: number
  /** Hourly buckets show the hour next to the date. */
  hourly: boolean
}

interface AlertDotProps {
  cx?: number
  cy?: number
  index?: number
  payload?: TrendPoint
}

function axisTicks(min: number): number[] {
  const span = 1 - min
  const step = span <= 0.25 ? 0.05 : span <= 0.5 ? 0.1 : 0.2
  const ticks: number[] = []
  for (let value = 1; value >= min - 1e-9; value -= step) {
    ticks.unshift(Math.round(value * 100) / 100)
  }
  return ticks
}

/**
 * DQS over time as an area with the alert threshold; orange points mark falls below the threshold with
 * a permanent label, as a DQS_BELOW_THRESHOLD notification was raised there (ADR-039).
 */
export function TrendChart({ points, threshold, domainMin, hourly }: TrendChartProps) {
  const pointLabel = (time: number) => (hourly ? `${formatDayMonth(new Date(time))} ${timeFormat.format(time)}` : formatDayMonth(new Date(time)))
  const alerts = points.filter((point) => point.alert !== null)
  const description =
    `Trend DQS: ${points.length} punktów, od ${formatPercent(points[0]?.dqs)} do ${formatPercent(points.at(-1)?.dqs)}` +
    (threshold !== null ? `, próg alertu ${formatPercent(threshold)}` : '') +
    (alerts.length > 0
      ? `. Spadki poniżej progu: ${alerts.map((point) => `${pointLabel(point.time)} ${formatPercent(point.alert)}`).join(', ')}.`
      : '.')

  function renderAlertDot({ cx, cy, index, payload }: AlertDotProps) {
    if (cx === undefined || cy === undefined || !payload || payload.alert === null) {
      return <g key={`alert-${index}`} />
    }
    const text = `${pointLabel(payload.time)} · ${formatPercent(payload.alert)} · alert DQS_BELOW_THRESHOLD`
    const width = text.length * 5.6 + 16
    // Labels in the right half open to the left, so they stay inside the plot.
    const x = (index ?? 0) > points.length / 2 ? cx - width + 8 : cx - 8
    return (
      <g key={`alert-${index}`}>
        <circle cx={cx} cy={cy} r={5} fill={ALERT_COLOR} stroke={SURFACE_COLOR} strokeWidth={2} />
        <rect x={x} y={cy + 12} width={width} height={22} rx={6} fill={SURFACE_COLOR} stroke="#3f3f46" />
        <text x={x + 8} y={cy + 27} fontSize={11} fill="#e4e4e7">
          {text}
        </text>
      </g>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <div role="img" aria-label={description} className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <XAxis
              dataKey="time"
              type="number"
              scale="time"
              domain={['dataMin', 'dataMax']}
              tickFormatter={(time: number) => formatDayMonth(new Date(time))}
              tick={{ fill: TICK_COLOR, fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: GRID_COLOR }}
              minTickGap={24}
            />
            <YAxis
              domain={[domainMin, 1]}
              ticks={axisTicks(domainMin)}
              tickFormatter={(value: number) => formatPercent(value, 0)}
              tick={{ fill: TICK_COLOR, fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: GRID_COLOR }}
              width={44}
            />
            {threshold !== null && <ReferenceLine y={threshold} stroke={GUIDE_COLOR} strokeDasharray="4 4" />}
            <Tooltip
              cursor={{ stroke: GUIDE_COLOR, strokeWidth: 1 }}
              contentStyle={{
                background: SURFACE_COLOR,
                border: '1px solid #3f3f46',
                borderRadius: 8,
                fontSize: 12,
                color: '#e4e4e7',
              }}
              labelFormatter={(time) => pointLabel(Number(time))}
              formatter={(value, name) =>
                name === 'alert'
                  ? [formatPercent(Number(value)), 'Minimum w przedziale (alert)']
                  : [formatPercent(Number(value)), 'DQS']
              }
            />
            <Area
              type="monotone"
              dataKey="dqs"
              name="dqs"
              stroke={LINE_COLOR}
              strokeWidth={2}
              fill={LINE_COLOR}
              fillOpacity={0.1}
              baseValue={domainMin}
              dot={points.length === 1 ? { r: 4, fill: LINE_COLOR } : false}
              activeDot={{ r: 4, fill: LINE_COLOR, stroke: SURFACE_COLOR, strokeWidth: 2 }}
              isAnimationActive={false}
            />
            <Line
              dataKey="alert"
              name="alert"
              stroke="none"
              dot={renderAlertDot}
              activeDot={false}
              legendType="none"
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="flex flex-wrap gap-5 text-xs text-zinc-400" aria-hidden="true">
        <span className="flex items-center gap-2">
          <span className="h-0.5 w-3.5 bg-sky-400" />
          DQS (DqsSnapshot)
        </span>
        {threshold !== null && (
          <span className="flex items-center gap-2">
            <span className="w-3.5 border-t-2 border-dashed border-zinc-400" />
            Próg alertu {formatPercent(threshold)}
          </span>
        )}
      </div>
    </div>
  )
}
