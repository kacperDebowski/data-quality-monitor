import { useRef, useState } from 'react'
import { executeRule, getRuleHistory } from '../../api/rules'
import type { Execution, RuleListItem } from '../../api/types'
import { Button } from '../../components/ui/Button'
import { usePolling } from '../../hooks/usePolling'
import { normalizeError } from '../../lib/errors'

const POLL_INTERVAL_MS = 2000
const POLL_TIMEOUT_MS = 30000

export type RunOutcome =
  | { kind: 'done'; rule: RuleListItem; execution: Execution }
  | { kind: 'timeout'; rule: RuleListItem }
  | { kind: 'error'; rule: RuleListItem; message: string }

interface RunRuleButtonProps {
  rule: RuleListItem
  onOutcome: (outcome: RunOutcome) => void
}

/**
 * Queues the rule and polls its history until an execution newer than the one known before the run
 * appears; the API has no task status endpoint (ADR-038).
 */
export function RunRuleButton({ rule, onOutcome }: RunRuleButtonProps) {
  const [queueing, setQueueing] = useState(false)
  const baselineIdRef = useRef(0)

  const polling = usePolling<Execution>({
    check: async (signal) => {
      const [latest] = await getRuleHistory(rule.id, { limit: 1 }, signal)
      return latest && latest.id > baselineIdRef.current ? latest : null
    },
    intervalMs: POLL_INTERVAL_MS,
    timeoutMs: POLL_TIMEOUT_MS,
    onDone: (execution) => onOutcome({ kind: 'done', rule, execution }),
    onTimeout: () => onOutcome({ kind: 'timeout', rule }),
    onError: (error) => onOutcome({ kind: 'error', rule, message: error.message }),
  })

  async function handleRun() {
    baselineIdRef.current = rule.last_execution?.id ?? 0
    setQueueing(true)
    try {
      await executeRule(rule.id)
      polling.start()
    } catch (error) {
      onOutcome({ kind: 'error', rule, message: normalizeError(error).message })
    } finally {
      setQueueing(false)
    }
  }

  const busy = queueing || polling.status === 'polling'
  return (
    <Button
      size="sm"
      onClick={handleRun}
      disabled={busy}
      aria-label={busy ? `Reguła „${rule.name}” w kolejce` : `Uruchom regułę „${rule.name}”`}
    >
      {busy ? 'W kolejce…' : 'Uruchom'}
    </Button>
  )
}
