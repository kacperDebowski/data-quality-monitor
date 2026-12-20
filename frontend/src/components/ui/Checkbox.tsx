import { useId, type InputHTMLAttributes } from 'react'

interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label: string
}

export function Checkbox({ label, id, className = '', ...props }: CheckboxProps) {
  const generatedId = useId()
  const checkboxId = id ?? generatedId
  return (
    <div className={`flex min-h-10 items-center gap-2.5 ${className}`}>
      <input
        id={checkboxId}
        type="checkbox"
        className="size-4 cursor-pointer accent-sky-400 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 disabled:cursor-not-allowed"
        {...props}
      />
      <label htmlFor={checkboxId} className="cursor-pointer text-[13px] text-zinc-200">
        {label}
      </label>
    </div>
  )
}
