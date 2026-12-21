import { Suspense } from 'react'
import { Outlet } from 'react-router-dom'
import { Skeleton } from '../ui/Skeleton'
import { Sidebar } from './Sidebar'

/** Placeholder while a lazily loaded screen arrives; the sidebar stays in place. */
function ScreenLoading() {
  return (
    <div className="flex flex-col gap-5" aria-busy="true">
      <span className="sr-only">Wczytywanie ekranu…</span>
      <Skeleton className="h-9 w-72 max-w-full" />
      <Skeleton className="h-40 w-full" />
    </div>
  )
}

export function AppShell() {
  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <Sidebar />
      <main className="flex min-w-0 flex-1 flex-col gap-5 px-8 py-7">
        <Suspense fallback={<ScreenLoading />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
