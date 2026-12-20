/** Placeholder block while data loads; size it with classes, e.g. "h-10 w-32". */
export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-md bg-zinc-800 motion-reduce:animate-none ${className}`} />
}
