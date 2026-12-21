import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import { ADMINS, RULE_EDITORS } from './auth/permissions'
import { RequireAuth } from './auth/RequireAuth'
import { RequireRole } from './auth/RequireRole'
import { AppShell } from './components/layout/AppShell'
import { ConnectionProvider } from './context/ConnectionContext'
import { UnreadCountProvider } from './context/UnreadCountProvider'
import { ConnectionsPage } from './pages/ConnectionsPage'
import { DashboardPage } from './pages/DashboardPage'
import { ExecutionsPage } from './pages/ExecutionsPage'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { NotificationsPage } from './pages/NotificationsPage'
import { PlaceholderPage } from './pages/PlaceholderPage'
import { ProfilingPage } from './pages/ProfilingPage'
import { RulesPage } from './pages/RulesPage'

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
              <Route path="users" element={<PlaceholderPage title="Użytkownicy" />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </AuthProvider>
  )
}

export default App
