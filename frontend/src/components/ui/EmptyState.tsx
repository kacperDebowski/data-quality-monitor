import type { ReactNode } from 'react'

interface EmptyStateProps {
  title: string
  description?: ReactNode
  action?: ReactNode
}

export function EmptyState({ title, description, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <p className="text-sm font-medium text-zinc-200">{title}</p>
      {description && <p className="max-w-md text-[13px] text-zinc-400">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}
