import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { loginPathWithNext } from './redirect'
import { useAuth } from './useAuth'

export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <div role="status" className="grid min-h-screen place-items-center text-sm text-zinc-400">
        Wczytywanie sesji…
      </div>
    )
  }
  if (status === 'anonymous') {
    return <Navigate to={loginPathWithNext(location.pathname + location.search)} replace />
  }
  return <Outlet />
}
