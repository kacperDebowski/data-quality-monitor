import axios from 'axios'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { getMe, login as requestToken } from '../api/auth'
import { setUnauthorizedHandler } from '../api/client'
import type { User } from '../api/types'
import { clearToken, getToken, setToken } from './tokenStorage'
import { AuthContext, type AuthContextValue, type AuthStatus } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const [user, setUser] = useState<User | null>(null)
  const [status, setStatus] = useState<AuthStatus>(() => (getToken() ? 'loading' : 'anonymous'))

  const resetSession = useCallback(() => {
    clearToken()
    setUser(null)
    setStatus('anonymous')
  }, [])

  // An expired token only clears the session; RequireAuth then redirects to /login with `next`.
  useEffect(() => {
    setUnauthorizedHandler(resetSession)
    return () => setUnauthorizedHandler(null)
  }, [resetSession])

  // Restores the session after a page reload from the token kept in sessionStorage.
  useEffect(() => {
    if (!getToken()) {
      return
    }
    const controller = new AbortController()
    getMe(controller.signal)
      .then((me) => {
        setUser(me)
        setStatus('authenticated')
      })
      .catch((error: unknown) => {
        if (axios.isCancel(error)) {
          return
        }
        // A 401 has already cleared the token; other failures keep it for the next attempt.
        setUser(null)
        setStatus('anonymous')
      })
    return () => controller.abort()
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const { access_token } = await requestToken(email, password)
    setToken(access_token)
    try {
      const me = await getMe()
      setUser(me)
      setStatus('authenticated')
    } catch (error) {
      clearToken()
      throw error
    }
  }, [])

  const logout = useCallback(() => {
    resetSession()
    navigate('/login', { replace: true })
  }, [navigate, resetSession])

  const value = useMemo<AuthContextValue>(
    () => ({ status, user, login, logout }),
    [status, user, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
