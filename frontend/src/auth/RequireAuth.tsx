import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { loginRedirectPath } from './redirect'
import { useAuth } from './useAuth'

export function RequireAuth() {
  const { status, anonymousReason } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <div role="status" className="grid min-h-screen place-items-center text-sm text-zinc-400">
        Wczytywanie sesji…
      </div>
    )
  }
  if (status === 'anonymous') {
    return <Navigate to={loginRedirectPath(location.pathname + location.search, anonymousReason)} replace />
  }
  return <Outlet />
}
