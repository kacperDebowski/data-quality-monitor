import axios from 'axios'
import { getToken } from '../auth/tokenStorage'

const LOGIN_PATH = '/auth/login'

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000',
  timeout: 30_000,
})

let unauthorizedHandler: (() => void) | null = null

/** Registers the reaction to an expired or invalid token (set by AuthProvider). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

apiClient.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

apiClient.interceptors.response.use(undefined, (error: unknown) => {
  // A 401 from the login form means wrong credentials, not an expired session.
  if (axios.isAxiosError(error) && error.response?.status === 401 && error.config?.url !== LOGIN_PATH) {
    unauthorizedHandler?.()
  }
  return Promise.reject(error)
})
