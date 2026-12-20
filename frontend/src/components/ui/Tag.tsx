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

interface TagProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: TagTone
  size?: TagSize
  /** Monospace for codes such as NULL_CHECK. */
  mono?: boolean
}

export function Tag({ tone = 'neutral', size = 'sm', mono = false, className = '', ...props }: TagProps) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md font-semibold whitespace-nowrap ${mono ? 'font-mono' : ''} ${SIZE_CLASSES[size]} ${TONE_CLASSES[tone]} ${className}`}
      {...props}
    />
  )
}
