export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true">
      <rect x="0.5" y="0.5" width="27" height="27" rx="7" className="fill-zinc-900 stroke-zinc-700" />
      <path
        d="M7 18l4-5 4 3 6-8"
        fill="none"
        className="stroke-sky-400"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
