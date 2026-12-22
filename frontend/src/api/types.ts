// Data transfer objects of the backend API (docs/FRONTEND.md, section 5).
// Enumerations use the lowercase values sent by the API; ratios are fractions from 0 to 1.

/** UTC timestamp without a zone designator, e.g. "2026-12-14T13:02:00". */
export type ApiDateTime = string

export type Role = 'admin' | 'steward' | 'viewer'
export type RuleType = 'built_in' | 'custom_sql'
export type CheckType = 'null_check' | 'duplicate' | 'regex' | 'range' | 'foreign_key'
export type Dimension = 'completeness' | 'uniqueness' | 'consistency' | 'format'
export type ExecutionStatus = 'success' | 'failed' | 'error'
export type ExecutionTrigger = 'manual' | 'scheduled'
export type NotificationKind = 'dqs_below_threshold' | 'rule_failed' | 'statistical_outlier'
export type DeliveryStatus = 'pending' | 'sent' | 'failed'
export type NotificationChannelType = 'webhook'

export interface StatusMessageResponse {
  status: string
  message: string
}

// --- Authentication and users ---

export interface TokenResponse {
  access_token: string
  token_type: string
}

export interface User {
  id: number
  email: string
  role: Role
  is_active: boolean
  created_at: ApiDateTime
}

export interface UserCreate {
  email: string
  password: string
  role: Role
}

export interface UserUpdate {
  role?: Role
  is_active?: boolean
  password?: string
}

// --- Connections ---

export interface Connection {
  id: number
  name: string
  /** URI with the password masked by the API. */
  connection_uri: string
  dqs_alert_threshold: number | null
  created_at: ApiDateTime
}

export interface ConnectionCreate {
  name: string
  connection_uri: string
  dqs_alert_threshold?: number | null
}

export interface ConnectionUpdate {
  name?: string
  /** null disables the DQS alert. */
  dqs_alert_threshold?: number | null
}

export interface ConnectionTestResult {
  connection_id: number
  ok: boolean
  message: string
  server_version: string | null
  duration_ms: number | null
}

export interface SourceColumn {
  name: string
  data_type: string
}

export interface SourceTable {
  schema_name: string
  name: string
  /** Name to use in target_table and ref_table. */
  qualified_name: string
  table_type: string
  columns: SourceColumn[]
}

export interface SourceSchema {
  connection_id: number
  tables: SourceTable[]
}

// --- Rules ---

export type EmptyParameters = Record<string, never>

export interface RegexParameters {
  pattern: string
}

export interface RangeParameters {
  min?: number | null
  max?: number | null
}

export interface ForeignKeyParameters {
  ref_table: string
  ref_column: string
}

export type RuleParameters = EmptyParameters | RegexParameters | RangeParameters | ForeignKeyParameters

interface RuleSettings {
  database_id: number
  name: string
  description?: string | null
  target_table: string
  max_anomaly_ratio?: number
  weight?: number
  interval_minutes?: number | null
  is_active?: boolean
}

export interface BuiltInRuleCreate extends RuleSettings {
  rule_type: 'built_in'
  check_type: CheckType
  target_column: string
  parameters: RuleParameters
  /** Omitted means the default dimension of the check type. */
  dimension?: Dimension
}

export interface CustomSqlRuleCreate extends RuleSettings {
  rule_type: 'custom_sql'
  custom_sql: string
  total_sql?: string | null
  dimension: Dimension
}

export type RuleCreate = BuiltInRuleCreate | CustomSqlRuleCreate

export interface RuleUpdate {
  name?: string
  description?: string | null
  dimension?: Dimension
  max_anomaly_ratio?: number
  weight?: number
  interval_minutes?: number | null
  is_active?: boolean
}

export interface Rule {
  id: number
  database_id: number
  name: string
  description: string | null
  rule_type: RuleType
  check_type: CheckType | null
  target_table: string
  target_column: string | null
  parameters: RuleParameters
  custom_sql: string | null
  total_sql: string | null
  max_anomaly_ratio: number
  weight: number
  interval_minutes: number | null
  is_active: boolean
  dimension: Dimension
  next_run_at: ApiDateTime | null
  created_at: ApiDateTime
}

export interface ExecuteResponse {
  status: 'queued'
  message: string
  task_id: string
}

// --- Executions ---

export interface Execution {
  id: number
  rule_id: number
  execution_time: ApiDateTime
  status: ExecutionStatus
  trigger: ExecutionTrigger
  anomaly_count: number | null
  rows_scanned: number | null
  duration_ms: number | null
  anomaly_ratio: number | null
  /** Can be null even when is_outlier is true (constant history). */
  zscore: number | null
  is_outlier: boolean
  error_message: string | null
}

/** Rule on GET /rules/ with its last execution of any status; null when never run (ADR-041). */
export interface RuleListItem extends Rule {
  last_execution: Execution | null
}

export interface ExecutionLogEntry extends Execution {
  rule_name: string
  rule_type: RuleType
  check_type: CheckType | null
  dimension: Dimension
  target_table: string
  target_column: string | null
}

export interface ExecutionLogResponse {
  total: number
  items: ExecutionLogEntry[]
}

// --- Dashboard ---

export interface StatusCounts {
  success: number
  failed: number
  error: number
  never_run: number
}

export interface Dashboard {
  connection_id: number
  dqs: number | null
  /** Keys only for dimensions that have a score. */
  dimension_scores: Partial<Record<Dimension, number>>
  rules_total: number
  rules_scored: number
  status_counts: StatusCounts
  anomalies_by_category: Record<string, number>
  last_execution_time: ApiDateTime | null
}

export interface DqsSnapshot {
  computed_at: ApiDateTime
  dqs: number
  dimension_scores: Partial<Record<Dimension, number>>
  /** Lowest DQS in the bucket; null without the bucket parameter. */
  dqs_min: number | null
}

export type TrendBucket = 'hour' | 'day'
export type QualityLevel = 'table' | 'column'

export interface QualityGroup {
  target_table: string
  target_column: string | null
  score: number | null
  rules_total: number
  rules_scored: number
  failed_rules: number
  anomaly_count: number
}

// --- Profiling ---

export interface ProfilingRequest {
  table: string
  column?: string | null
}

export interface ProfilingQueued {
  status: 'queued'
  task_id: string
  target_table: string
  target_column: string | null
}

export interface ValueFrequency {
  value: string
  count: number
}

export interface ProfilingResult {
  id: number
  target_table: string
  target_column: string
  profiled_at: ApiDateTime
  row_count: number
  null_count: number
  distinct_count: number
  min_value: string | null
  max_value: string | null
  value_distribution: ValueFrequency[]
  duration_ms: number
}

// --- Notifications ---

export interface Notification {
  id: number
  database_id: number
  rule_id: number | null
  kind: NotificationKind
  message: string
  created_at: ApiDateTime
  acknowledged_at: ApiDateTime | null
  /** Webhook deliveries of the notification; empty when the source has no matching channel. */
  deliveries: NotificationDelivery[]
}

export interface NotificationDelivery {
  id: number
  channel_id: number
  /** Scheme and host of the receiver, without the path and the secret. */
  channel_label: string
  status: DeliveryStatus
  attempts: number
  last_attempt_at: ApiDateTime | null
  error_message: string | null
}

// --- Notification channels (admin only) ---

export interface NotificationChannel {
  id: number
  database_id: number
  channel_type: NotificationChannelType
  /** The API never returns the full address or the secret. */
  url_label: string
  kinds: NotificationKind[]
  is_active: boolean
  created_at: ApiDateTime
}

export interface NotificationChannelCreate {
  url: string
  secret: string
  kinds: NotificationKind[]
  is_active: boolean
}

/** Omitted fields stay unchanged; an omitted secret keeps the current one. */
export interface NotificationChannelUpdate {
  url?: string
  secret?: string
  kinds?: NotificationKind[]
  is_active?: boolean
}

export interface ChannelTestResult {
  channel_id: number
  ok: boolean
  message: string
  status_code: number | null
  duration_ms: number | null
}
