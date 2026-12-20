import { apiClient } from './client'
import type { TokenResponse, User } from './types'

export async function login(email: string, password: string): Promise<TokenResponse> {
  // OAuth2 password flow: form-encoded body with the e-mail in the username field.
  const form = new URLSearchParams({ username: email, password })
  const response = await apiClient.post<TokenResponse>('/auth/login', form)
  return response.data
}

export async function getMe(signal?: AbortSignal): Promise<User> {
  const response = await apiClient.get<User>('/auth/me', { signal })
  return response.data
}
