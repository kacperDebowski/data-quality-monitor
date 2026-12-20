import type { ComponentProps } from 'react'

type ButtonVariant = 'primary' | 'secondary' | 'danger'
type ButtonSize = 'md' | 'sm'

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: 'bg-zinc-50 font-semibold text-zinc-950 hover:bg-zinc-200',
  secondary: 'border border-zinc-700 bg-zinc-900 font-medium text-zinc-50 hover:bg-zinc-800',
  danger: 'border border-rose-400/40 bg-zinc-900 font-medium text-rose-300 hover:bg-rose-400/10',
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  md: 'min-h-10 rounded-lg px-4 text-[13px]',
  sm: 'min-h-8 rounded-md px-2.5 text-xs',
}

interface ButtonProps extends ComponentProps<'button'> {
  variant?: ButtonVariant
  size?: ButtonSize
}

export function Button({ variant = 'secondary', size = 'md', type = 'button', className = '', ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex cursor-pointer items-center justify-center gap-2 whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 disabled:cursor-not-allowed disabled:opacity-50 ${SIZE_CLASSES[size]} ${VARIANT_CLASSES[variant]} ${className}`}
      {...props}
    />
  )
}
