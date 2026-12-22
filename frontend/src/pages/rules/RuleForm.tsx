import { useState, type FormEvent, type ReactNode, type Ref } from 'react'
import { getSourceSchema } from '../../api/connections'
import { SIDE_PANEL_LAYOUTS } from '../../lib/layout'
import { createRule, deleteRule, updateRule } from '../../api/rules'
import type {
  CheckType,
  Dimension,
  ForeignKeyParameters,
  RangeParameters,
  RegexParameters,
  Rule,
  RuleType,
  SourceSchema,
} from '../../api/types'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { ErrorState } from '../../components/ui/ErrorState'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import { SegmentedControl } from '../../components/ui/SegmentedControl'
import { Select, type SelectOption } from '../../components/ui/Select'
import { Textarea } from '../../components/ui/Textarea'
import { useResource } from '../../hooks/useResource'
import { normalizeError } from '../../lib/errors'
import { CHECK_TYPE_FORM_LABELS, DIMENSION_LABELS } from '../../lib/labels'
import {
  CHECK_TYPES,
  DEFAULT_DIMENSION_BY_CHECK_TYPE,
  DIMENSIONS,
  EMPTY_RULE_FORM,
  buildRuleCreatePayload,
  buildRuleUpdatePayload,
  ruleToEditValues,
  type RuleEditValues,
  type RuleFormValues,
} from '../../lib/rules'

const RULE_TYPE_OPTIONS: { value: RuleType; label: string }[] = [
  { value: 'built_in', label: 'Wbudowana' },
  { value: 'custom_sql', label: 'Własne SQL' },
]

const CHECK_TYPE_OPTIONS: SelectOption[] = CHECK_TYPES.map((type) => ({
  value: type,
  label: CHECK_TYPE_FORM_LABELS[type],
}))

const DIMENSION_OPTIONS: SelectOption[] = DIMENSIONS.map((dimension) => ({
  value: dimension,
  label: DIMENSION_LABELS[dimension],
}))

const decimalFormat = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 6 })

export interface RulePrefill {
  table: string
  column: string
}

interface RulePanelProps {
  connectionId: number
  /** Rule in edit mode; null shows the "Nowa reguła" form. */
  editingRule: Rule | null
  prefill: RulePrefill | null
  onCreated: (rule: Rule) => void
  onSaved: (rule: Rule) => void
  onDeleted: (rule: Rule) => void
  /** The rule was removed elsewhere (404 on delete). */
  onMissing: (rule: Rule) => void
  onCloseEdit: () => void
  /** Heading of the edit mode, focused when the panel is brought into view. */
  editHeadingRef?: Ref<HTMLHeadingElement>
}

/**
 * Side panel of the catalog for stewards and admins. The create form stays mounted while a rule is
 * edited, so a half-filled new rule survives opening and closing the edit mode.
 */
export function RulePanel({
  connectionId,
  editingRule,
  prefill,
  onCreated,
  onSaved,
  onDeleted,
  onMissing,
  onCloseEdit,
  editHeadingRef,
}: RulePanelProps) {
  const schema = useResource((signal) => getSourceSchema(connectionId, signal), [connectionId])

  return (
    <div className={`flex flex-col gap-4 ${SIDE_PANEL_LAYOUTS.rules.stickyClass}`}>
      <div hidden={editingRule !== null}>
        <Card title="Nowa reguła">
          <RuleCreateForm
            connectionId={connectionId}
            schema={schema.data}
            schemaLoading={schema.loading}
            schemaError={schema.error?.message ?? null}
            onRetrySchema={schema.reload}
            prefill={prefill}
            onCreated={onCreated}
          />
        </Card>
      </div>
      {editingRule && (
        <Card title="Edycja reguły" titleRef={editHeadingRef}>
          <RuleEditForm
            key={editingRule.id}
            rule={editingRule}
            onSaved={onSaved}
            onDeleted={onDeleted}
            onMissing={onMissing}
            onClose={onCloseEdit}
          />
        </Card>
      )}
    </div>
  )
}

// --- Create ---

interface RuleCreateFormProps {
  connectionId: number
  schema: SourceSchema | null
  schemaLoading: boolean
  schemaError: string | null
  onRetrySchema: () => void
  prefill: RulePrefill | null
  onCreated: (rule: Rule) => void
}

function columnOptions(schema: SourceSchema | null, table: string): SelectOption[] {
  const columns = schema?.tables.find((item) => item.qualified_name === table)?.columns ?? []
  return columns.map((column) => ({ value: column.name, label: `${column.name} · ${column.data_type}` }))
}

function RuleCreateForm({
  connectionId,
  schema,
  schemaLoading,
  schemaError,
  onRetrySchema,
  prefill,
  onCreated,
}: RuleCreateFormProps) {
  const [values, setValues] = useState<RuleFormValues>(() => ({
    ...EMPTY_RULE_FORM,
    table: prefill?.table ?? '',
    column: prefill?.column ?? '',
  }))
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function update<K extends keyof RuleFormValues>(key: K, value: RuleFormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
    setCreated(null)
  }

  const tableOptions: SelectOption[] = (schema?.tables ?? []).map((table) => ({
    value: table.qualified_name,
    label: table.qualified_name,
  }))
  const schemaPlaceholder = schemaLoading && !schema ? 'Wczytywanie schematu…' : 'Wybierz'
  const schemaDisabled = !schema
  const isBuiltIn = values.ruleType === 'built_in'

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const result = buildRuleCreatePayload(values, connectionId)
    if (!result.ok) {
      setError(result.error)
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const rule = await createRule(result.payload)
      setValues(EMPTY_RULE_FORM)
      setCreated(`Utworzono regułę „${rule.name}”.`)
      onCreated(rule)
    } catch (submitError) {
      setError(normalizeError(submitError).message)
    } finally {
      setSubmitting(false)
    }
  }

  let targetFields: ReactNode
  if (schemaError && !schema) {
    targetFields = <ErrorState message={schemaError} onRetry={onRetrySchema} />
  } else {
    targetFields = (
      <div className="flex flex-col gap-1.5">
        <div className={`grid gap-3 ${isBuiltIn ? 'grid-cols-2' : ''}`}>
          <Select
            label="Tabela"
            options={tableOptions}
            placeholder={schemaPlaceholder}
            disabled={schemaDisabled}
            value={values.table}
            onChange={(event) => {
              const table = event.target.value
              setValues((current) => ({ ...current, table, column: '' }))
              setCreated(null)
            }}
          />
          {isBuiltIn && (
            <Select
              label="Kolumna"
              options={columnOptions(schema, values.table)}
              placeholder={schemaPlaceholder}
              disabled={schemaDisabled || !values.table}
              value={values.column}
              onChange={(event) => update('column', event.target.value)}
            />
          )}
        </div>
        <span className="text-xs text-zinc-400">Listy z introspekcji schematu źródła.</span>
      </div>
    )
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
      <Input label="Nazwa" value={values.name} onChange={(event) => update('name', event.target.value)} maxLength={100} />
      <SegmentedControl
        label="Rodzaj reguły"
        options={RULE_TYPE_OPTIONS}
        value={values.ruleType}
        onChange={(ruleType) => update('ruleType', ruleType)}
        fullWidth
      />
      {isBuiltIn && (
        <Select
          label="Typ kontroli"
          options={CHECK_TYPE_OPTIONS}
          value={values.checkType}
          onChange={(event) => update('checkType', event.target.value as CheckType)}
        />
      )}
      {targetFields}
      {isBuiltIn ? (
        <CheckParameters values={values} schema={schema} schemaPlaceholder={schemaPlaceholder} update={update} />
      ) : (
        <>
          <Textarea
            label="Zapytanie zliczające anomalie"
            mono
            rows={4}
            value={values.customSql}
            onChange={(event) => update('customSql', event.target.value)}
          />
          <Input
            label="Mianownik (opcjonalny total_sql)"
            mono
            placeholder="domyślnie COUNT(*) z tabeli"
            value={values.totalSql}
            onChange={(event) => update('totalSql', event.target.value)}
          />
        </>
      )}
      <Select
        label="Wymiar jakości"
        options={DIMENSION_OPTIONS}
        placeholder={
          isBuiltIn
            ? `Domyślnie: ${DIMENSION_LABELS[DEFAULT_DIMENSION_BY_CHECK_TYPE[values.checkType]]}`
            : 'Wybierz wymiar (wymagany)'
        }
        value={values.dimension}
        onChange={(event) => update('dimension', event.target.value as Dimension | '')}
      />
      <ScheduleFields
        threshold={values.threshold}
        weight={values.weight}
        interval={values.interval}
        onChange={(key, value) => update(key, value)}
      />
      <Checkbox
        label="Reguła aktywna"
        checked={values.isActive}
        onChange={(event) => update('isActive', event.target.checked)}
      />
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      {created && <InlineAlert tone="success">{created}</InlineAlert>}
      <Button type="submit" variant="primary" disabled={submitting}>
        {submitting ? 'Tworzenie…' : 'Utwórz regułę'}
      </Button>
    </form>
  )
}

interface CheckParametersProps {
  values: RuleFormValues
  schema: SourceSchema | null
  schemaPlaceholder: string
  update: <K extends keyof RuleFormValues>(key: K, value: RuleFormValues[K]) => void
}

function CheckParameters({ values, schema, schemaPlaceholder, update }: CheckParametersProps) {
  switch (values.checkType) {
    case 'regex':
      return (
        <Input
          label="Wzorzec"
          mono
          maxLength={1000}
          value={values.pattern}
          onChange={(event) => update('pattern', event.target.value)}
        />
      )
    case 'range':
      return (
        <div className="grid grid-cols-2 gap-3">
          <Input
            label="Minimum"
            inputMode="decimal"
            value={values.rangeMin}
            onChange={(event) => update('rangeMin', event.target.value)}
          />
          <Input
            label="Maksimum"
            inputMode="decimal"
            value={values.rangeMax}
            onChange={(event) => update('rangeMax', event.target.value)}
          />
        </div>
      )
    case 'foreign_key':
      return (
        <div className="grid grid-cols-2 gap-3">
          <Select
            label="Tabela referencyjna"
            options={(schema?.tables ?? []).map((table) => ({ value: table.qualified_name, label: table.qualified_name }))}
            placeholder={schemaPlaceholder}
            disabled={!schema}
            value={values.refTable}
            onChange={(event) => {
              update('refTable', event.target.value)
              update('refColumn', '')
            }}
          />
          <Select
            label="Kolumna referencyjna"
            options={columnOptions(schema, values.refTable)}
            placeholder={schemaPlaceholder}
            disabled={!schema || !values.refTable}
            value={values.refColumn}
            onChange={(event) => update('refColumn', event.target.value)}
          />
        </div>
      )
    default:
      return <p className="text-xs text-zinc-400">Ta kontrola nie ma parametrów.</p>
  }
}

interface ScheduleFieldsProps {
  threshold: string
  weight: string
  interval: string
  onChange: (key: 'threshold' | 'weight' | 'interval', value: string) => void
}

function ScheduleFields({ threshold, weight, interval, onChange }: ScheduleFieldsProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="grid grid-cols-3 gap-3">
        <Input
          label="Próg (%)"
          inputMode="decimal"
          value={threshold}
          onChange={(event) => onChange('threshold', event.target.value)}
        />
        <Input label="Waga" inputMode="decimal" value={weight} onChange={(event) => onChange('weight', event.target.value)} />
        <Input
          label="Co ile min"
          inputMode="numeric"
          value={interval}
          onChange={(event) => onChange('interval', event.target.value)}
        />
      </div>
      <span className="text-xs text-zinc-400">Puste „Co ile min” oznacza uruchamianie tylko ręcznie.</span>
    </div>
  )
}

// --- Edit ---

interface RuleEditFormProps {
  rule: Rule
  onSaved: (rule: Rule) => void
  onDeleted: (rule: Rule) => void
  onMissing: (rule: Rule) => void
  onClose: () => void
}

function DefinitionRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-zinc-400">{label}</dt>
      <dd className="text-[13px] break-all text-zinc-200">{children}</dd>
    </div>
  )
}

function ruleParameterRows(rule: Rule): ReactNode {
  switch (rule.check_type) {
    case 'regex':
      return (
        <DefinitionRow label="Wzorzec">
          <span className="font-mono text-xs">{(rule.parameters as RegexParameters).pattern}</span>
        </DefinitionRow>
      )
    case 'range': {
      const { min, max } = rule.parameters as RangeParameters
      const bounds = [
        min !== null && min !== undefined ? `od ${decimalFormat.format(min)}` : null,
        max !== null && max !== undefined ? `do ${decimalFormat.format(max)}` : null,
      ]
      return <DefinitionRow label="Zakres">{bounds.filter(Boolean).join(' ')}</DefinitionRow>
    }
    case 'foreign_key': {
      const { ref_table: refTable, ref_column: refColumn } = rule.parameters as ForeignKeyParameters
      return (
        <DefinitionRow label="Odwołanie">
          <span className="font-mono text-xs">
            {refTable}.{refColumn}
          </span>
        </DefinitionRow>
      )
    }
    default:
      return null
  }
}

function RuleDefinition({ rule }: { rule: Rule }) {
  return (
    <dl className="flex flex-col gap-2.5 rounded-lg border border-zinc-800 bg-zinc-950/40 p-3">
      <DefinitionRow label="Kontrola">
        {rule.check_type ? CHECK_TYPE_FORM_LABELS[rule.check_type] : 'Własne SQL (CUSTOM_SQL)'}
      </DefinitionRow>
      <DefinitionRow label="Cel">
        <span className="font-mono text-xs">
          {rule.target_table}
          {rule.target_column && `.${rule.target_column}`}
        </span>
      </DefinitionRow>
      {ruleParameterRows(rule)}
      {rule.custom_sql && (
        <DefinitionRow label="Zapytanie zliczające anomalie">
          <pre className="font-mono text-xs whitespace-pre-wrap">{rule.custom_sql}</pre>
        </DefinitionRow>
      )}
      {rule.rule_type === 'custom_sql' && (
        <DefinitionRow label="Mianownik">
          <span className="font-mono text-xs">{rule.total_sql ?? 'COUNT(*) z tabeli'}</span>
        </DefinitionRow>
      )}
      <p className="text-xs text-zinc-400">Definicji kontroli nie można zmienić; utwórz nową regułę.</p>
    </dl>
  )
}

function RuleEditForm({ rule, onSaved, onDeleted, onMissing, onClose }: RuleEditFormProps) {
  const [values, setValues] = useState<RuleEditValues>(() => ruleToEditValues(rule))
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  function update<K extends keyof RuleEditValues>(key: K, value: RuleEditValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const result = buildRuleUpdatePayload(values, rule)
    if (!result.ok) {
      setError(result.error)
      return
    }
    if (Object.keys(result.payload).length === 0) {
      onClose()
      return
    }
    setSaving(true)
    setError(null)
    try {
      onSaved(await updateRule(rule.id, result.payload))
    } catch (saveError) {
      setError(normalizeError(saveError).message)
      setSaving(false)
    }
  }

  async function handleDelete() {
    setDeleteError(null)
    try {
      await deleteRule(rule.id)
      setDeleteOpen(false)
      onDeleted(rule)
    } catch (removeError) {
      const apiError = normalizeError(removeError)
      if (apiError.status === 404) {
        // Deleted elsewhere: the page explains it, since the panel closes with the reloaded list.
        setDeleteOpen(false)
        onMissing(rule)
        return
      }
      setDeleteError(apiError.message)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
      <RuleDefinition rule={rule} />
      <Input label="Nazwa" value={values.name} onChange={(event) => update('name', event.target.value)} maxLength={100} />
      <Textarea label="Opis" rows={3} value={values.description} onChange={(event) => update('description', event.target.value)} />
      <Select
        label="Wymiar jakości"
        options={DIMENSION_OPTIONS}
        value={values.dimension}
        onChange={(event) => update('dimension', event.target.value as Dimension)}
      />
      <ScheduleFields
        threshold={values.threshold}
        weight={values.weight}
        interval={values.interval}
        onChange={(key, value) => update(key, value)}
      />
      <Checkbox
        label="Reguła aktywna"
        checked={values.isActive}
        onChange={(event) => update('isActive', event.target.checked)}
      />
      {error && <InlineAlert tone="error">{error}</InlineAlert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={saving}>
          {saving ? 'Zapisywanie…' : 'Zapisz zmiany'}
        </Button>
        <Button onClick={onClose} disabled={saving}>
          Anuluj
        </Button>
        <Button
          variant="danger"
          className="ml-auto"
          disabled={saving}
          onClick={() => {
            setDeleteError(null)
            setDeleteOpen(true)
          }}
        >
          Usuń regułę
        </Button>
      </div>
      <ConfirmDialog
        open={deleteOpen}
        title={`Usunąć regułę „${rule.name}”?`}
        description="Usunięcie reguły usuwa również jej historię wykonań i powiadomienia."
        confirmLabel="Usuń regułę"
        error={deleteError}
        onConfirm={handleDelete}
        onCancel={() => setDeleteOpen(false)}
      />
    </form>
  )
}
