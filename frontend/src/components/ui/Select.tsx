import { useId, type ReactNode, type SelectHTMLAttributes } from 'react'
import { FIELD_CONTROL_CLASSES, FieldShell, type FieldLabelVariant } from './FieldShell'

export interface SelectOption {
  value: string
  label: string
  disabled?: boolean
}

interface SelectProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, 'children'> {
  label: string
  labelVariant?: FieldLabelVariant
  options: SelectOption[]
  /** Text of an empty first option, e.g. a prompt to choose. */
  placeholder?: string
  hint?: ReactNode
  error?: string | null
}

export function Select({ label, labelVariant, options, placeholder, hint, error, id, className = '', ...props }: SelectProps) {
  const generatedId = useId()
  const selectId = id ?? generatedId
  const describedBy = error ? `${selectId}-error` : hint ? `${selectId}-hint` : undefined
  return (
    <FieldShell id={selectId} label={label} labelVariant={labelVariant} hint={hint} error={error}>
      <select
        id={selectId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={`${FIELD_CONTROL_CLASSES} min-h-10 cursor-pointer py-2 ${error ? 'border-rose-400/60' : 'border-zinc-700'} ${className}`}
        {...props}
      >
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map((option) => (
          <option key={option.value} value={option.value} disabled={option.disabled}>
            {option.label}
          </option>
        ))}
      </select>
    </FieldShell>
  )
}
