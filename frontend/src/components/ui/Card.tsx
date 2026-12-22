import type { HTMLAttributes, ReactNode, Ref } from 'react'

interface CardProps extends Omit<HTMLAttributes<HTMLElement>, 'title'> {
  title?: ReactNode
  actions?: ReactNode
  /** Read or inactive content (e.g. an acknowledged notification). */
  muted?: boolean
  /** Brighter border for content that needs attention (e.g. an unread notification). */
  highlighted?: boolean
  /** Ref of the title heading; makes it focusable from script, e.g. to announce an opened panel. */
  titleRef?: Ref<HTMLHeadingElement>
}

export function Card({
  title,
  actions,
  muted = false,
  highlighted = false,
  titleRef,
  className = '',
  children,
  ...props
}: CardProps) {
  return (
    <section
      className={`flex min-w-0 flex-col gap-4 rounded-xl border p-5 ${highlighted ? 'border-zinc-600' : 'border-zinc-800'} ${muted ? 'bg-zinc-900/60' : 'bg-zinc-900'} ${className}`}
      {...props}
    >
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          {title && (
            <h2
              ref={titleRef}
              tabIndex={titleRef ? -1 : undefined}
              className="text-[15px] font-semibold text-zinc-50 focus:outline-none"
            >
              {title}
            </h2>
          )}
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}
