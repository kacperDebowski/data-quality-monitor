import { useId, type InputHTMLAttributes, type ReactNode } from 'react'
import { FIELD_CONTROL_CLASSES, FieldShell } from './FieldShell'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: ReactNode
  error?: string | null
  mono?: boolean
}

export function Input({ label, hint, error, mono = false, id, className = '', ...props }: InputProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const describedBy = error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined
  return (
    <FieldShell id={inputId} label={label} hint={hint} error={error}>
      <input
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={`${FIELD_CONTROL_CLASSES} min-h-10 py-2.5 ${error ? 'border-rose-400/60' : 'border-zinc-700'} ${mono ? 'font-mono text-xs' : ''} ${className}`}
        {...props}
      />
    </FieldShell>
  )
}
