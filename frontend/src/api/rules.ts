import { apiClient } from './client'
import type {
  Execution,
  ExecuteResponse,
  Rule,
  RuleCreate,
  RuleListItem,
  RuleUpdate,
  StatusMessageResponse,
} from './types'

/** The catalog filters on the client, so it loads every rule of the source at once. */
const RULE_LIST_LIMIT = 500

export async function listRules(databaseId: number, signal?: AbortSignal): Promise<RuleListItem[]> {
  const response = await apiClient.get<RuleListItem[]>('/rules/', {
    params: { database_id: databaseId, limit: RULE_LIST_LIMIT },
    signal,
  })
  return response.data
}

export async function createRule(payload: RuleCreate): Promise<Rule> {
  const response = await apiClient.post<Rule>('/rules/', payload)
  return response.data
}

export async function updateRule(id: number, changes: RuleUpdate): Promise<Rule> {
  const response = await apiClient.patch<Rule>(`/rules/${id}`, changes)
  return response.data
}

export async function deleteRule(id: number): Promise<StatusMessageResponse> {
  const response = await apiClient.delete<StatusMessageResponse>(`/rules/${id}`)
  return response.data
}

export async function executeRule(id: number): Promise<ExecuteResponse> {
  const response = await apiClient.post<ExecuteResponse>(`/rules/${id}/execute`)
  return response.data
}

export interface RuleHistoryParams {
  limit?: number
  offset?: number
  /** ISO timestamps (toISOString()); `to` means execution_time <= to. */
  from?: string
  to?: string
}

export async function getRuleHistory(
  ruleId: number,
  params: RuleHistoryParams = {},
  signal?: AbortSignal,
): Promise<Execution[]> {
  const response = await apiClient.get<Execution[]>(`/rules/${ruleId}/history`, { params, signal })
  return response.data
}
