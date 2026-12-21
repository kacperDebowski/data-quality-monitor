import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import { ADMINS, RULE_EDITORS } from './auth/permissions'
import { RequireAuth } from './auth/RequireAuth'
import { RequireRole } from './auth/RequireRole'
import { AppShell } from './components/layout/AppShell'
import { ConnectionProvider } from './context/ConnectionContext'
import { UnreadCountProvider } from './context/UnreadCountProvider'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'

// Screens behind the login load on demand, so Recharts and the larger pages stay out of the first bundle.
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((module) => ({ default: module.DashboardPage })))
const ConnectionsPage = lazy(() =>
  import('./pages/ConnectionsPage').then((module) => ({ default: module.ConnectionsPage })),
)
const RulesPage = lazy(() => import('./pages/RulesPage').then((module) => ({ default: module.RulesPage })))
const ExecutionsPage = lazy(() => import('./pages/ExecutionsPage').then((module) => ({ default: module.ExecutionsPage })))
const NotificationsPage = lazy(() =>
  import('./pages/NotificationsPage').then((module) => ({ default: module.NotificationsPage })),
)
const ProfilingPage = lazy(() => import('./pages/ProfilingPage').then((module) => ({ default: module.ProfilingPage })))
const UsersPage = lazy(() => import('./pages/UsersPage').then((module) => ({ default: module.UsersPage })))

// import.meta.env.DEV is a build-time constant, so production builds drop the gallery chunk entirely.
const UiGalleryPage = import.meta.env.DEV ? lazy(() => import('./pages/dev/UiGalleryPage')) : null

function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {UiGalleryPage && (
          <Route
            path="/dev/ui"
            element={
              <Suspense fallback={null}>
                <UiGalleryPage />
              </Suspense>
            }
          />
        )}
        <Route element={<RequireAuth />}>
          <Route
            element={
              <ConnectionProvider>
                <UnreadCountProvider>
                  <AppShell />
                </UnreadCountProvider>
              </ConnectionProvider>
            }
          >
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="connections" element={<ConnectionsPage />} />
            <Route path="rules" element={<RulesPage />} />
            <Route path="executions" element={<ExecutionsPage />} />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route element={<RequireRole roles={RULE_EDITORS} />}>
              <Route path="profiling" element={<ProfilingPage />} />
            </Route>
            <Route element={<RequireRole roles={ADMINS} />}>
              <Route path="users" element={<UsersPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </AuthProvider>
  )
}

export default App
