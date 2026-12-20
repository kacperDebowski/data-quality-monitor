import { useId, type ReactNode, type TextareaHTMLAttributes } from 'react'
import { FIELD_CONTROL_CLASSES, FieldShell } from './FieldShell'

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: string
  hint?: ReactNode
  error?: string | null
  /** Monospace font for SQL and other code. */
  mono?: boolean
}

export function Textarea({ label, hint, error, mono = false, id, rows = 4, className = '', ...props }: TextareaProps) {
  const generatedId = useId()
  const textareaId = id ?? generatedId
  const describedBy = error ? `${textareaId}-error` : hint ? `${textareaId}-hint` : undefined
  return (
    <FieldShell id={textareaId} label={label} hint={hint} error={error}>
      <textarea
        id={textareaId}
        rows={rows}
        spellCheck={mono ? false : undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={`${FIELD_CONTROL_CLASSES} resize-y py-2.5 ${error ? 'border-rose-400/60' : 'border-zinc-700'} ${mono ? 'font-mono text-xs leading-relaxed' : ''} ${className}`}
        {...props}
      />
    </FieldShell>
  )
}
