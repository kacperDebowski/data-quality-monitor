import type { ExecutionStatus } from '../../api/types'
import { codeLabel } from '../../lib/labels'
import { Tag, type TagTone } from './Tag'

const STATUS_TONES: Record<ExecutionStatus, TagTone> = {
  success: 'success',
  failed: 'warning',
  error: 'danger',
}

interface StatusBadgeProps {
  status: ExecutionStatus | null | undefined
  /** Text when there is no result, e.g. "nieuruchomiona". */
  emptyLabel?: string
  title?: string
}

export function StatusBadge({ status, emptyLabel = 'brak', title }: StatusBadgeProps) {
  if (!status) {
    return (
      <Tag tone="neutral" title={title}>
        {emptyLabel}
      </Tag>
    )
  }
  return (
    <Tag tone={STATUS_TONES[status]} title={title}>
      {codeLabel(status)}
    </Tag>
  )
}
