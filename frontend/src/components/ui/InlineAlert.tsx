import type { ReactNode } from 'react'
import { Button } from './Button'

type AlertTone = 'success' | 'error'

const TONE_CLASSES: Record<AlertTone, string> = {
  success: 'border-teal-400/30 bg-teal-400/8',
  error: 'border-rose-400/30 bg-rose-400/8',
}

interface InlineAlertProps {
  tone: AlertTone
  children: ReactNode
  /** Shows a close button. */
  onDismiss?: () => void
}

export function InlineAlert({ tone, children, onDismiss }: InlineAlertProps) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-center gap-2.5 rounded-lg border px-3 py-2.5 text-[13px] text-zinc-200 ${TONE_CLASSES[tone]}`}
    >
      <div className="min-w-0 flex-1">{children}</div>
      {onDismiss && (
        <Button size="sm" onClick={onDismiss} aria-label="Zamknij komunikat">
          Zamknij
        </Button>
      )}
    </div>
  )
}
