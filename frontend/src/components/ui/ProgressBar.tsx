type ProgressTone = 'accent' | 'warning' | 'success' | 'danger'
type ProgressSize = 'xs' | 'sm' | 'md'

const TONE_CLASSES: Record<ProgressTone, string> = {
  accent: 'bg-sky-400',
  warning: 'bg-orange-400',
  success: 'bg-teal-400',
  danger: 'bg-rose-400',
}

const SIZE_CLASSES: Record<ProgressSize, string> = {
  xs: 'h-1',
  sm: 'h-1.5',
  md: 'h-2',
}

interface ProgressBarProps {
  /** Fraction from 0 to 1; null draws an empty track. */
  value: number | null | undefined
  /** Fraction from 0 to 1 marked with a vertical line, e.g. the DQS alert threshold. */
  threshold?: number | null
  tone?: ProgressTone
  size?: ProgressSize
  /** Accessible description, e.g. "Data Quality Score 93,8%". */
  label: string
}

function clampFraction(value: number): number {
  return Math.min(Math.max(value, 0), 1)
}

export function ProgressBar({ value, threshold, tone = 'accent', size = 'sm', label }: ProgressBarProps) {
  const hasValue = value !== null && value !== undefined && !Number.isNaN(value)
  return (
    <div role="img" aria-label={label} className={`relative w-full rounded-full bg-zinc-800 ${SIZE_CLASSES[size]}`}>
      {hasValue && (
        <div
          className={`h-full rounded-full ${TONE_CLASSES[tone]}`}
          style={{ width: `${clampFraction(value) * 100}%` }}
        />
      )}
      {threshold !== null && threshold !== undefined && (
        <div
          aria-hidden="true"
          className="absolute -top-1 h-[calc(100%+8px)] w-0.5 -translate-x-1/2 bg-zinc-50"
          style={{ left: `${clampFraction(threshold) * 100}%` }}
        />
      )}
    </div>
  )
}
