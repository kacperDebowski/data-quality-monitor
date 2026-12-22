import { useRef, useState } from 'react'
import { retryDelivery } from '../../api/notifications'
import type { DeliveryStatus, NotificationDelivery } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { normalizeError } from '../../lib/errors'
import {
  canRetryDelivery,
  deliveryStatusLabel,
  deliverySummary,
  shouldReloadAfterRetryError,
} from '../../lib/notifications'

// The word carries the state; the symbol and the colour only repeat it.
const STATUS_LOOK: Record<DeliveryStatus, { symbol: string; className: string }> = {
  sent: { symbol: '✓', className: 'text-teal-300' },
  pending: { symbol: '…', className: 'text-zinc-200' },
  failed: { symbol: '!', className: 'text-rose-300' },
}

interface DeliveryListProps {
  deliveries: NotificationDelivery[]
  canRetry: boolean
  onRetried: (delivery: NotificationDelivery) => void
  /** A 409 retry: the delivery changed meanwhile, so the list has to be read again. */
  onConflict: () => void
}

export function DeliveryList({ deliveries, canRetry, onRetried, onConflict }: DeliveryListProps) {
  const [retryingId, setRetryingId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)

  async function handleRetry(delivery: NotificationDelivery) {
    setRetryingId(delivery.id)
    setError(null)
    try {
      onRetried(await retryDelivery(delivery.id))
      // The "Ponów" button disappears with the queued delivery, so focus would fall to the page body.
      headingRef.current?.focus()
    } catch (retryError) {
      // 503 (queue unavailable) and 409 (already retried) come with a Polish message from the API.
      const apiError = normalizeError(retryError)
      setError(apiError.message)
      if (shouldReloadAfterRetryError(apiError.status)) {
        onConflict()
      }
    } finally {
      setRetryingId(null)
    }
  }

  return (
    <div className="flex flex-col gap-2 border-t border-zinc-800 pt-3">
      <h2
        ref={headingRef}
        tabIndex={-1}
        className="text-[11px] font-medium tracking-[0.06em] text-zinc-400 uppercase focus:outline-none"
      >
        Dostarczanie
      </h2>
      <ul className="flex flex-col gap-2">
        {deliveries.map((delivery) => {
          const look = STATUS_LOOK[delivery.status]
          return (
            <li key={delivery.id} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px]">
                  <span className={`font-medium ${look.className}`}>
                    <span aria-hidden="true" className="mr-1 inline-block w-3 text-center">
                      {look.symbol}
                    </span>
                    {deliveryStatusLabel(delivery.status)}
                  </span>
                  <span className="text-zinc-400">
                    Webhook · <span className="font-mono text-xs break-all text-zinc-300">{delivery.channel_label}</span>
                  </span>
                </div>
                <span className="text-xs text-zinc-400">{deliverySummary(delivery)}</span>
                {delivery.status === 'failed' && delivery.error_message && (
                  <span className="text-xs text-zinc-300">Błąd: {delivery.error_message}</span>
                )}
              </div>
              {canRetry && canRetryDelivery(delivery) && (
                <Button
                  size="sm"
                  onClick={() => handleRetry(delivery)}
                  disabled={retryingId !== null}
                  aria-label={`Ponów dostawę do ${delivery.channel_label}`}
                >
                  {retryingId === delivery.id ? 'Ponawianie…' : 'Ponów'}
                </Button>
              )}
            </li>
          )
        })}
      </ul>
      {error && (
        <InlineAlert tone="error" onDismiss={() => setError(null)}>
          {error}
        </InlineAlert>
      )}
    </div>
  )
}
