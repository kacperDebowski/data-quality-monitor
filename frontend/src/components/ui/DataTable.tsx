import type { KeyboardEvent, ReactNode } from 'react'

export interface DataTableColumn<T> {
  key: string
  header: ReactNode
  render: (row: T) => ReactNode
  align?: 'left' | 'right'
  /** Classes of the body cells, e.g. "font-mono" or a width. */
  className?: string
  /** Hides the column below the given breakpoint, to narrow wide tables on small screens. */
  hideBelow?: HideBelow
}

type HideBelow = 'xl'

// Literal class names, so that Tailwind generates them.
const HIDE_BELOW_CLASSES: Record<HideBelow, string> = {
  xl: 'hidden xl:table-cell',
}

function visibilityClass(hideBelow: HideBelow | undefined): string {
  return hideBelow ? HIDE_BELOW_CLASSES[hideBelow] : ''
}

type RowKey = string | number

interface DataTableProps<T> {
  columns: DataTableColumn<T>[]
  rows: T[]
  rowKey: (row: T) => RowKey
  /** DOM id of the row, e.g. to scroll a linked row into view. */
  rowId?: (row: T) => string
  /** Accessible table name, visually hidden. */
  caption: string
  onRowClick?: (row: T) => void
  selectedKey?: RowKey | null
  rowClassName?: (row: T) => string
  /** Content of a single row shown when there are no rows. */
  empty?: ReactNode
  /** Narrower cell padding and wrapping headers, for wide tables beside a side panel. */
  compact?: boolean
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  rowId,
  caption,
  onRowClick,
  selectedKey,
  rowClassName,
  empty,
  compact = false,
}: DataTableProps<T>) {
  const paddingX = compact ? 'px-2' : 'px-3'

  function handleRowKeyDown(event: KeyboardEvent<HTMLTableRowElement>, row: T) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onRowClick?.(row)
    }
  }

  return (
    <div className="w-full overflow-x-auto">
      <table className="w-full border-separate border-spacing-0 text-[13px] tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={`border-b border-zinc-800 ${paddingX} py-2.5 text-xs font-medium ${compact ? '' : 'whitespace-nowrap'} text-zinc-400 ${
                  column.align === 'right' ? 'text-right' : 'text-left'
                } ${visibilityClass(column.hideBelow)}`}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && empty !== undefined && (
            <tr>
              <td colSpan={columns.length} className="px-3 py-6 text-center text-zinc-400">
                {empty}
              </td>
            </tr>
          )}
          {rows.map((row) => {
            const key = rowKey(row)
            const selected = selectedKey !== undefined && selectedKey !== null && key === selectedKey
            const interactive = Boolean(onRowClick)
            return (
              <tr
                key={key}
                id={rowId?.(row)}
                tabIndex={interactive ? 0 : undefined}
                aria-current={selected ? 'true' : undefined}
                onClick={interactive ? () => onRowClick?.(row) : undefined}
                onKeyDown={interactive ? (event) => handleRowKeyDown(event, row) : undefined}
                className={`group ${interactive ? 'cursor-pointer hover:bg-zinc-800/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sky-400' : ''} ${
                  selected ? 'bg-zinc-800/70' : ''
                } ${rowClassName?.(row) ?? ''}`}
              >
                {columns.map((column) => (
                  <td
                    key={column.key}
                    className={`border-b border-zinc-800 ${paddingX} py-[11px] align-middle group-last:border-b-0 ${
                      column.align === 'right' ? 'text-right' : 'text-left'
                    } ${visibilityClass(column.hideBelow)} ${column.className ?? ''}`}
                  >
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
