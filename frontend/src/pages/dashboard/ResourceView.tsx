import type { ReactNode } from 'react'
import { ErrorState } from '../../components/ui/ErrorState'
import { Skeleton } from '../../components/ui/Skeleton'
import type { Resource } from '../../hooks/useResource'

interface ResourceViewProps<T> {
  resource: Resource<T>
  /** Classes of the loading placeholder, sized like the content. */
  skeletonClassName?: string
  children: (data: T) => ReactNode
}

/** Loading, error and data states of one dashboard card; data stays visible while it reloads. */
export function ResourceView<T>({ resource, skeletonClassName = 'h-24 w-full', children }: ResourceViewProps<T>) {
  if (resource.data !== null) {
    return children(resource.data)
  }
  if (resource.error) {
    return <ErrorState message={resource.error.message} onRetry={resource.reload} />
  }
  return <Skeleton className={skeletonClassName} />
}
