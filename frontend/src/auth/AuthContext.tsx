import axios from 'axios'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { getMe, login as requestToken } from '../api/auth'
import { setUnauthorizedHandler } from '../api/client'
import type { User } from '../api/types'
import type { AnonymousReason } from './redirect'
import { clearToken, getToken, setToken } from './tokenStorage'
import { AuthContext, type AuthContextValue, type AuthStatus } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [status, setStatus] = useState<AuthStatus>(() => (getToken() ? 'loading' : 'anonymous'))
  const [anonymousReason, setAnonymousReason] = useState<AnonymousReason>('no_session')

  // RequireAuth turns the reason into the login address: with `next` for an ended session, without it after logout.
  const endSession = useCallback((reason: AnonymousReason) => {
    clearToken()
    setUser(null)
    setAnonymousReason(reason)
    setStatus('anonymous')
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => endSession('no_session'))
    return () => setUnauthorizedHandler(null)
  }, [endSession])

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
        setAnonymousReason('no_session')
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

  const logout = useCallback(() => endSession('logout'), [endSession])

  const value = useMemo<AuthContextValue>(
    () => ({ status, anonymousReason, user, login, logout }),
    [status, anonymousReason, user, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
