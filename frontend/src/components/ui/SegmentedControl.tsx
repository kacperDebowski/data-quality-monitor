import { useRef, type KeyboardEvent } from 'react'

export interface SegmentedOption<T extends string> {
  value: T
  label: string
}

interface SegmentedControlProps<T extends string> {
  options: SegmentedOption<T>[]
  value: T
  onChange: (value: T) => void
  /** Accessible name of the group, e.g. "Zakres trendu". */
  label: string
  size?: 'sm' | 'md'
  /** Stretch segments to the full width (e.g. a form mode switch). */
  fullWidth?: boolean
}

const NEXT_KEYS = ['ArrowRight', 'ArrowDown']
const PREVIOUS_KEYS = ['ArrowLeft', 'ArrowUp']

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  label,
  size = 'md',
  fullWidth = false,
}: SegmentedControlProps<T>) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])

  // Radio group pattern: one tab stop, arrows move and select.
  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null
    if (NEXT_KEYS.includes(event.key)) {
      nextIndex = (index + 1) % options.length
    } else if (PREVIOUS_KEYS.includes(event.key)) {
      nextIndex = (index - 1 + options.length) % options.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = options.length - 1
    }
    if (nextIndex === null) {
      return
    }
    event.preventDefault()
    onChange(options[nextIndex].value)
    buttons.current[nextIndex]?.focus()
  }

  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={`gap-0.5 rounded-lg border border-zinc-800 bg-zinc-950 p-[3px] ${fullWidth ? 'flex w-full' : 'inline-flex'}`}
    >
      {options.map((option, index) => {
        const selected = option.value === value
        return (
          <button
            key={option.value}
            ref={(element) => {
              buttons.current[index] = element
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => handleKeyDown(event, index)}
            className={`cursor-pointer rounded-md px-3 whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 ${
              size === 'sm' ? 'min-h-8 text-xs' : 'min-h-[34px] text-[13px]'
            } ${fullWidth ? 'flex-1' : ''} ${selected ? 'bg-zinc-800 text-zinc-50' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
