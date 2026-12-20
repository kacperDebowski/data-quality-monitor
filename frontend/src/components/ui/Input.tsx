import { useId, type InputHTMLAttributes } from 'react'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
}

export function Input({ label, id, className = '', ...props }: InputProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-xs font-medium text-zinc-300">
        {label}
      </label>
      <input
        id={inputId}
        className={`min-h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2.5 text-[13px] text-zinc-50 placeholder:text-zinc-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 disabled:opacity-50 ${className}`}
        {...props}
      />
    </div>
  )
}
