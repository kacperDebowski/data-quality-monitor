import type { HTMLAttributes } from 'react'

export type TagTone = 'neutral' | 'success' | 'warning' | 'danger' | 'accent'
type TagSize = 'sm' | 'md'

const TONE_CLASSES: Record<TagTone, string> = {
  neutral: 'bg-zinc-800 text-zinc-300',
  success: 'bg-teal-400/12 text-teal-300',
  warning: 'bg-orange-400/12 text-orange-300',
  danger: 'bg-rose-400/12 text-rose-300',
  accent: 'bg-sky-400 text-sky-950',
}

const SIZE_CLASSES: Record<TagSize, string> = {
  sm: 'px-1.5 py-0.5 text-[11px]',
  md: 'px-2 py-[3px] text-xs',
}

/** Plain information chip, e.g. "Dodano 02.12.2026" on a source card. */
const CHIP_CLASSES = 'bg-zinc-800 px-2 py-1 text-xs font-normal text-zinc-200'

interface TagProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: TagTone
  size?: TagSize
  /** "badge": bold status or code; "chip": plain information (tone and size do not apply). */
  variant?: 'badge' | 'chip'
  /** Monospace for codes such as NULL_CHECK. */
  mono?: boolean
}

export function Tag({ tone = 'neutral', size = 'sm', variant = 'badge', mono = false, className = '', ...props }: TagProps) {
  const look = variant === 'chip' ? CHIP_CLASSES : `font-semibold ${SIZE_CLASSES[size]} ${TONE_CLASSES[tone]}`
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md whitespace-nowrap ${mono ? 'font-mono' : ''} ${look} ${className}`}
      {...props}
    />
  )
}
