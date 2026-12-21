import { ADMINS, RULE_EDITORS, hasRole } from '../auth/permissions'
import { useAuth } from '../auth/useAuth'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { Skeleton } from '../components/ui/Skeleton'
import { useConnections } from '../context/useConnections'
import { ConnectionCard } from './connections/ConnectionCard'
import { NewConnectionForm } from './connections/NewConnectionForm'

function CardSkeleton() {
  return (
    <Card>
      <Skeleton className="h-5 w-48" />
      <Skeleton className="h-4 w-80 max-w-full" />
      <div className="flex gap-2">
        <Skeleton className="h-6 w-36" />
        <Skeleton className="h-6 w-32" />
      </div>
    </Card>
  )
}

export function ConnectionsPage() {
  const { user } = useAuth()
  const { connections, loading, error, reload } = useConnections()
  const isAdmin = hasRole(user, ADMINS)
  const canTest = hasRole(user, RULE_EDITORS)

  let content
  if (loading && connections.length === 0) {
    content = (
      <>
        <CardSkeleton />
        <CardSkeleton />
      </>
    )
  } else if (error && connections.length === 0) {
    content = (
      <Card>
        <ErrorState message={error.message} onRetry={reload} />
      </Card>
    )
  } else if (connections.length === 0) {
    content = (
      <Card>
        {isAdmin ? (
          <EmptyState
            title="Dodaj pierwsze połączenie"
            description="Uzupełnij formularz „Nowe połączenie”, aby rozpocząć monitorowanie bazy PostgreSQL."
          />
        ) : (
          <EmptyState title="Brak źródeł danych" description="Połączenia dodaje administrator." />
        )}
      </Card>
    )
  } else {
    content = connections.map((connection) => (
      <ConnectionCard key={connection.id} connection={connection} canTest={canTest} canManage={isAdmin} />
    ))
  }

  return (
    <>
      <PageHeader
        context="Monitorowane źródła PostgreSQL"
        title="Bazy danych"
        actions={!isAdmin && <span className="text-xs text-zinc-400">Dodawanie i usuwanie połączeń: rola ADMIN</span>}
      />
      <div className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${isAdmin ? 'lg:grid-cols-3' : ''}`}>
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-2">{content}</div>
        {isAdmin && <NewConnectionForm />}
      </div>
    </>
  )
}
