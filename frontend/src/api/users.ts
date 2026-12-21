import { apiClient } from './client'
import type { User, UserCreate, UserUpdate } from './types'

export async function listUsers(signal?: AbortSignal): Promise<User[]> {
  const response = await apiClient.get<User[]>('/users/', { signal })
  return response.data
}

export async function createUser(payload: UserCreate): Promise<User> {
  const response = await apiClient.post<User>('/users/', payload)
  return response.data
}

export async function updateUser(id: number, changes: UserUpdate): Promise<User> {
  const response = await apiClient.patch<User>(`/users/${id}`, changes)
  return response.data
}
