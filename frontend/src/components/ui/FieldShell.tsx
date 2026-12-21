import type { ReactNode } from 'react'

export const FIELD_CONTROL_CLASSES =
  'w-full rounded-lg border bg-zinc-950 px-3 text-[13px] text-zinc-50 placeholder:text-zinc-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 disabled:cursor-not-allowed disabled:opacity-50'

/** "field": form label; "section": small upper-case caption, e.g. the source switch in the sidebar. */
export type FieldLabelVariant = 'field' | 'section'

const LABEL_CLASSES: Record<FieldLabelVariant, string> = {
  field: 'text-xs font-medium text-zinc-300',
  section: 'text-[11px] font-medium tracking-[0.06em] text-zinc-400 uppercase',
}

interface FieldShellProps {
  id: string
  label: string
  labelVariant?: FieldLabelVariant
  hideLabel?: boolean
  hint?: ReactNode
  error?: string | null
  children: ReactNode
}

/** Label, control and optional hint or error; the control refers to them through aria-describedby. */
export function FieldShell({
  id,
  label,
  labelVariant = 'field',
  hideLabel = false,
  hint,
  error,
  children,
}: FieldShellProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className={hideLabel ? 'sr-only' : LABEL_CLASSES[labelVariant]}>
        {label}
      </label>
      {children}
      {hint && !error && (
        <span id={`${id}-hint`} className="text-xs text-zinc-400">
          {hint}
        </span>
      )}
      {error && (
        <span id={`${id}-error`} className="text-xs text-rose-300">
          {error}
        </span>
      )}
    </div>
  )
}
