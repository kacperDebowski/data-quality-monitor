import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Button } from './Button'
import { InlineAlert } from './InlineAlert'

interface ConfirmDialogProps {
  open: boolean
  title: string
  description: ReactNode
  confirmLabel: string
  cancelLabel?: string
  /** Destructive actions use the danger button. */
  tone?: 'danger' | 'primary'
  /**
   * May return a promise; both buttons stay disabled until it settles. The caller handles API errors
   * itself and passes the message in `error`; the dialog then stays open so the user can retry or cancel.
   */
  onConfirm: () => void | Promise<void>
  error?: string | null
  onCancel: () => void
}

/**
 * Built on the native modal <dialog>: showModal() makes the rest of the page inert
 * (focus cannot leave the dialog), Esc fires "cancel" and focus returns to the opener on close.
 */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Anuluj',
  tone = 'danger',
  onConfirm,
  onCancel,
  error,
}: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  const [busy, setBusy] = useState(false)
  const titleId = useId()
  const descriptionId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) {
      return
    }
    if (open && !dialog.open) {
      dialog.showModal()
      // The safe choice gets focus first.
      cancelRef.current?.focus()
    } else if (!open && dialog.open) {
      dialog.close()
    }
  }, [open])

  async function handleConfirm() {
    setBusy(true)
    try {
      await onConfirm()
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onCancel={(event) => {
        // Esc: React state decides whether the dialog closes.
        event.preventDefault()
        if (!busy) {
          onCancel()
        }
      }}
      className="m-auto w-[min(440px,calc(100vw-32px))] rounded-xl border border-zinc-700 bg-zinc-900 p-0 text-zinc-200 backdrop:bg-zinc-950/70"
    >
      <div className="flex flex-col gap-4 p-5">
        <h2 id={titleId} className="text-[15px] font-semibold text-zinc-50">
          {title}
        </h2>
        <div id={descriptionId} className="text-[13px] text-zinc-300">
          {description}
        </div>
        {error && <InlineAlert tone="error">{error}</InlineAlert>}
        <div className="flex justify-end gap-2">
          <Button ref={cancelRef} onClick={onCancel} disabled={busy}>
            {cancelLabel}
          </Button>
          <Button variant={tone} onClick={handleConfirm} disabled={busy}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </dialog>
  )
}
