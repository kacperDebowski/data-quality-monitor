import type { ReactNode } from 'react'

interface PageHeaderProps {
  title: string
  /** Line above the title, e.g. the selected source. */
  context?: ReactNode
  actions?: ReactNode
}

export function PageHeader({ title, context, actions }: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-1">
        {context && <span className="text-[13px] text-zinc-400">{context}</span>}
        <h1 className="text-[26px] font-semibold tracking-tight text-zinc-50">{title}</h1>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </header>
  )
}
