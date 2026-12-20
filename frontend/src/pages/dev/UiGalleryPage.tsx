import { useState, type ReactNode } from 'react'
import type { ExecutionStatus } from '../../api/types'
import { PageHeader } from '../../components/layout/PageHeader'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { DataTable, type DataTableColumn } from '../../components/ui/DataTable'
import { EmptyState } from '../../components/ui/EmptyState'
import { ErrorState } from '../../components/ui/ErrorState'
import { InlineAlert } from '../../components/ui/InlineAlert'
import { Input } from '../../components/ui/Input'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { SegmentedControl } from '../../components/ui/SegmentedControl'
import { Select } from '../../components/ui/Select'
import { Skeleton } from '../../components/ui/Skeleton'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { Tag } from '../../components/ui/Tag'
import { Textarea } from '../../components/ui/Textarea'
import { formatDate, formatDateTime, formatTime } from '../../lib/dates'
import { formatDuration, formatInt, formatPercent, formatZ } from '../../lib/format'
import { CHECK_TYPE_FORM_LABELS, DIMENSION_LABELS, codeLabel } from '../../lib/labels'
import { pluralPl } from '../../lib/plural'
import { mean, sampleStdDev } from '../../lib/stats'

// Development-only gallery (route /dev/ui, excluded from production builds).

interface SampleRow {
  id: number
  table: string
  score: number | null
  status: ExecutionStatus | null
  anomalies: number
  scanned: number
}

const SAMPLE_ROWS: SampleRow[] = [
  { id: 1, table: 'public.customers', score: 0.912, status: 'failed', anomalies: 268, scanned: 6540 },
  { id: 2, table: 'public.orders', score: 0.954, status: 'success', anomalies: 0, scanned: 48210 },
  { id: 3, table: 'public.order_items', score: null, status: 'error', anomalies: 0, scanned: 0 },
  { id: 4, table: 'public.products', score: null, status: null, anomalies: 0, scanned: 0 },
]

const SAMPLE_COLUMNS: DataTableColumn<SampleRow>[] = [
  { key: 'table', header: 'Tabela', render: (row) => row.table, className: 'font-mono text-[11.5px]' },
  {
    key: 'score',
    header: 'Wynik',
    render: (row) => (
      <div className="flex min-w-32 items-center gap-2.5">
        <span className="w-12">{formatPercent(row.score)}</span>
        <ProgressBar value={row.score} size="xs" tone={row.score !== null && row.score < 0.93 ? 'warning' : 'accent'} label="Wynik" />
      </div>
    ),
  },
  { key: 'status', header: 'Status', render: (row) => <StatusBadge status={row.status} /> },
  {
    key: 'anomalies',
    header: 'Anomalie',
    align: 'right',
    render: (row) => `${formatInt(row.anomalies)} / ${formatInt(row.scanned)}`,
  },
]

const HISTORY = [0.004, 0.006, 0.005, 0.007, 0.005, 0.006]

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card title={title}>
      <div className="flex flex-col gap-4">{children}</div>
    </Card>
  )
}

function Row({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-3">{children}</div>
}

export default function UiGalleryPage() {
  const [range, setRange] = useState<'7' | '30' | '90'>('30')
  const [mode, setMode] = useState<'built_in' | 'custom_sql'>('built_in')
  const [selectedRow, setSelectedRow] = useState<number | null>(1)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [lastAction, setLastAction] = useState('brak')

  const now = new Date()

  return (
    <div className="mx-auto flex max-w-[1200px] flex-col gap-5 px-8 py-7">
      <PageHeader context="Tryb deweloperski" title="Galeria komponentów" />

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Przyciski">
          <Row>
            <Button variant="primary">Utwórz regułę</Button>
            <Button>Odśwież</Button>
            <Button variant="danger">Usuń</Button>
            <Button disabled>Zablokowany</Button>
          </Row>
          <Row>
            <Button size="sm">Uruchom</Button>
            <Button size="sm" disabled>
              W kolejce…
            </Button>
          </Row>
        </Section>

        <Section title="Znaczniki i statusy">
          <Row>
            <StatusBadge status="success" />
            <StatusBadge status="failed" />
            <StatusBadge status="error" />
            <StatusBadge status={null} />
            <StatusBadge status={null} emptyLabel="nieuruchomiona" />
          </Row>
          <Row>
            <Tag>Próg alertu DQS: 90,0%</Tag>
            <Tag mono>{codeLabel('null_check')}</Tag>
            <Tag tone="accent">ODCHYLENIE</Tag>
            <Tag tone="warning">nieaktywna</Tag>
          </Row>
          <Row>
            <Tag size="md" tone="accent">
              Odchylenie statystyczne
            </Tag>
            <Tag size="md" tone="warning">
              Reguła nie przeszła
            </Tag>
            <Tag size="md" tone="danger">
              DQS poniżej progu
            </Tag>
          </Row>
        </Section>

        <Section title="Paski postępu">
          <ProgressBar value={0.938} threshold={0.9} label="DQS 93,8%, próg 90,0%" />
          <ProgressBar value={0.874} threshold={0.9} tone="warning" label="DQS 87,4%, próg 90,0%" />
          <ProgressBar value={0.62} size="md" label="Rozkład 62%" />
          <ProgressBar value={0.12} size="xs" tone="warning" label="NULL 12%" />
          <ProgressBar value={null} label="Brak wyniku" />
        </Section>

        <Section title="Przełączniki">
          <Row>
            <SegmentedControl
              label="Zakres trendu"
              size="sm"
              value={range}
              onChange={setRange}
              options={[
                { value: '7', label: '7 dni' },
                { value: '30', label: '30 dni' },
                { value: '90', label: '90 dni' },
              ]}
            />
            <span className="text-xs text-zinc-400">wybrano: {range}</span>
          </Row>
          <SegmentedControl
            label="Rodzaj reguły"
            fullWidth
            value={mode}
            onChange={setMode}
            options={[
              { value: 'built_in', label: 'Wbudowana' },
              { value: 'custom_sql', label: 'Własne SQL' },
            ]}
          />
        </Section>

        <Section title="Pola formularza">
          <Input label="Nazwa" placeholder="np. Hurtownia produkcyjna" />
          <Input
            label="Adres URI PostgreSQL"
            mono
            placeholder="postgresql://uzytkownik:haslo@host:5432/baza"
            hint="Hasło jest szyfrowane (Fernet) i nie jest zwracane przez API."
          />
          <Input label="Próg alertu DQS (%)" type="number" defaultValue="120" error="Wartość musi mieścić się w zakresie 0–100." />
          <Select
            label="Typ kontroli"
            options={Object.entries(CHECK_TYPE_FORM_LABELS).map(([value, label]) => ({ value, label }))}
          />
          <Select
            label="Wymiar jakości"
            placeholder="Domyślnie: Formaty"
            options={Object.entries(DIMENSION_LABELS).map(([value, label]) => ({ value, label }))}
          />
          <Textarea label="Zapytanie zliczające anomalie" mono placeholder="SELECT COUNT(*) FROM public.orders WHERE ..." />
          <Checkbox label="Reguła aktywna" defaultChecked />
        </Section>

        <Section title="Komunikaty i dialog">
          <InlineAlert tone="success">Połączenie działa · PostgreSQL 15.8 · 42 ms</InlineAlert>
          <InlineAlert tone="error">Nieprawidłowy e-mail lub hasło.</InlineAlert>
          <Row>
            <Button variant="danger" onClick={() => setDialogOpen(true)}>
              Otwórz dialog
            </Button>
            <span className="text-xs text-zinc-400">ostatnia akcja: {lastAction}</span>
          </Row>
          <ConfirmDialog
            open={dialogOpen}
            title="Usunąć połączenie?"
            description="Usunięcie połączenia usuwa również jego reguły i historię wykonań."
            confirmLabel="Usuń połączenie"
            onConfirm={async () => {
              await new Promise((resolve) => setTimeout(resolve, 600))
              setLastAction('potwierdzono')
              setDialogOpen(false)
            }}
            onCancel={() => {
              setLastAction('anulowano')
              setDialogOpen(false)
            }}
          />
        </Section>
      </div>

      <Card title="Tabela" actions={<span className="text-xs text-zinc-400">wiersz klikalny i dostępny z klawiatury</span>}>
        <DataTable
          caption="Przykładowa tabela"
          columns={SAMPLE_COLUMNS}
          rows={SAMPLE_ROWS}
          rowKey={(row) => row.id}
          selectedKey={selectedRow}
          onRowClick={(row) => setSelectedRow(row.id)}
        />
        <DataTable caption="Pusta tabela" columns={SAMPLE_COLUMNS} rows={[]} rowKey={(row) => row.id} empty="Brak danych." />
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Ładowanie">
          <Skeleton className="h-10 w-32" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
        </Card>
        <Card title="Stan pusty">
          <EmptyState
            title="Brak źródeł danych"
            description="Dodaj pierwsze połączenie, aby rozpocząć monitorowanie."
            action={<Button variant="primary">Dodaj połączenie</Button>}
          />
        </Card>
        <Card title="Stan błędu">
          <ErrorState message="Brak połączenia z serwerem API." onRetry={() => setLastAction('ponowiono')} />
        </Card>
      </div>

      <Card title="Formatery" muted>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1.5 text-[13px]">
          <dt className="text-zinc-400">formatPercent(0.938)</dt>
          <dd>{formatPercent(0.938)}</dd>
          <dt className="text-zinc-400">formatPercent(0.01, 2)</dt>
          <dd>{formatPercent(0.01, 2)}</dd>
          <dt className="text-zinc-400">formatInt(6540)</dt>
          <dd>{formatInt(6540)}</dd>
          <dt className="text-zinc-400">formatZ(-0.4) / formatZ(16)</dt>
          <dd>
            {formatZ(-0.4)} / {formatZ(16)}
          </dd>
          <dt className="text-zinc-400">formatDuration(30012)</dt>
          <dd>{formatDuration(30012)}</dd>
          <dt className="text-zinc-400">formatDateTime / formatTime / formatDate</dt>
          <dd>
            {formatDateTime(now)} / {formatTime(now)} / {formatDate(now)}
          </dd>
          <dt className="text-zinc-400">pluralPl</dt>
          <dd>{[1, 2, 5, 12, 22].map((n) => pluralPl(n, 'reguła', 'reguły', 'reguł')).join(', ')}</dd>
          <dt className="text-zinc-400">mean / sampleStdDev</dt>
          <dd>
            {formatPercent(mean(HISTORY), 2)} / {formatPercent(sampleStdDev(HISTORY), 2)}
          </dd>
        </dl>
      </Card>
    </div>
  )
}
