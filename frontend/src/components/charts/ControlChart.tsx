import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { formatPercent } from '../../lib/format'

// Colors of the visual system (docs/FRONTEND.md 7): sky accent for data, zinc for recessive marks.
const LINE_COLOR = '#38bdf8'
const SURFACE_COLOR = '#18181b'
const GUIDE_COLOR = '#71717a'
const LABEL_COLOR = '#a1a1aa'

interface ControlChartProps {
  /** Anomaly ratios of previous executions, oldest first. */
  previous: number[]
  current: number
  /** max_anomaly_ratio of the rule; null hides the threshold line. */
  threshold: number | null
}

interface Point {
  index: number
  ratio: number
}

interface DotProps {
  cx?: number
  cy?: number
  index?: number
}

/**
 * Anomaly ratio of the previous executions with the current one highlighted at the end and the rule
 * threshold as a dashed guide; a single series, so no legend.
 */
export function ControlChart({ previous, current, threshold }: ControlChartProps) {
  const data: Point[] = [...previous, current].map((ratio, index) => ({ index, ratio }))
  const lastIndex = data.length - 1
  const maxValue = Math.max(current, threshold ?? 0, ...previous)
  const description =
    `Odsetek anomalii: ${previous.length} poprzednich wykonań` +
    (previous.length > 0
      ? ` od ${formatPercent(Math.min(...previous), 2)} do ${formatPercent(Math.max(...previous), 2)}`
      : '') +
    `, bieżące ${formatPercent(current, 2)}` +
    (threshold !== null ? `, próg reguły ${formatPercent(threshold, 2)}.` : '.')

  function renderDot({ cx, cy, index }: DotProps) {
    if (index !== lastIndex || cx === undefined || cy === undefined) {
      return <g key={`dot-${index}`} />
    }
    return (
      <g key="dot-current">
        <circle cx={cx} cy={cy} r={5} fill={LINE_COLOR} stroke={SURFACE_COLOR} strokeWidth={2} />
        <text x={cx - 8} y={cy - 4} textAnchor="end" fontSize={11} fill={LINE_COLOR}>
          {formatPercent(current, 2)}
        </text>
      </g>
    )
  }

  return (
    <div role="img" aria-label={description} className="h-40 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 18, right: 8, bottom: 4, left: 4 }}>
          <XAxis dataKey="index" hide />
          <YAxis hide domain={[0, maxValue > 0 ? maxValue * 1.15 : 0.01]} />
          {threshold !== null && (
            <ReferenceLine
              y={threshold}
              stroke={GUIDE_COLOR}
              strokeDasharray="4 4"
              label={{
                value: `próg reguły ${formatPercent(threshold, 2)}`,
                position: 'insideTopLeft',
                fill: LABEL_COLOR,
                fontSize: 11,
              }}
            />
          )}
          <Tooltip
            cursor={{ stroke: GUIDE_COLOR, strokeWidth: 1 }}
            contentStyle={{
              background: SURFACE_COLOR,
              border: '1px solid #3f3f46',
              borderRadius: 8,
              fontSize: 12,
              color: '#e4e4e7',
            }}
            labelFormatter={(index) => (index === lastIndex ? 'Bieżące wykonanie' : `Poprzednie wykonanie ${Number(index) + 1}`)}
            formatter={(value) => [formatPercent(Number(value), 2), 'Odsetek anomalii']}
          />
          <Line
            type="linear"
            dataKey="ratio"
            stroke={LINE_COLOR}
            strokeWidth={2}
            dot={renderDot}
            activeDot={{ r: 4, fill: LINE_COLOR, stroke: SURFACE_COLOR, strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
