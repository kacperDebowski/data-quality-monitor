import type { ReactNode } from 'react'

type AlertTone = 'success' | 'error'

const TONE_CLASSES: Record<AlertTone, string> = {
  success: 'border-teal-400/30 bg-teal-400/8',
  error: 'border-rose-400/30 bg-rose-400/8',
}

export function InlineAlert({ tone, children }: { tone: AlertTone; children: ReactNode }) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-center gap-2.5 rounded-lg border px-3 py-2.5 text-[13px] text-zinc-200 ${TONE_CLASSES[tone]}`}
    >
      {children}
    </div>
  )
}
