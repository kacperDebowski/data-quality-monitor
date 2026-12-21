import { Link } from 'react-router-dom'
import type { RuleListItem } from '../../api/types'
import { Card } from '../../components/ui/Card'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { Resource } from '../../hooks/useResource'
import { attentionCaption, rulesNeedingAttention } from '../../lib/dashboard'
import { ResourceView } from './ResourceView'

export function AttentionCard({ rules }: { rules: Resource<RuleListItem[]> }) {
  return (
    <Card title="Reguły wymagające uwagi">
      <ResourceView resource={rules} skeletonClassName="h-40 w-full">
        {(items) => {
          const attention = rulesNeedingAttention(items)
          return attention.length === 0 ? (
            <p className="text-[13px] text-zinc-400">Brak reguł wymagających uwagi.</p>
          ) : (
            <ul className="flex flex-col">
              {attention.map((rule) => (
                <li key={rule.id} className="flex flex-col gap-1 border-b border-zinc-800 py-3 first:pt-0 last:border-b-0">
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-[13px] font-medium text-zinc-50">{rule.name}</span>
                    <StatusBadge status={rule.last_execution?.status} />
                  </div>
                  <span className="text-xs break-words text-zinc-400">{attentionCaption(rule)}</span>
                </li>
              ))}
            </ul>
          )
        }}
      </ResourceView>
      <Link to="/rules" className="mt-auto text-[13px] text-sky-300 underline underline-offset-2 hover:text-sky-200">
        Otwórz katalog reguł {'\u2192'}
      </Link>
    </Card>
  )
}
