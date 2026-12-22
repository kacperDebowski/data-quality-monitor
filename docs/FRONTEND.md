# Frontend: specyfikacja implementacji

Dokument opisuje, co i w jakiej kolejności ma zostać zaimplementowane we `frontend/`, żeby aplikacja odpowiadała makietom z `docs/mockups/` i faktycznemu API z gałęzi `feature/model-api`. Jest źródłem prawdy dla kroków F0 do F12 oraz B1 do B3 (B3 opisuje `docs/MODEL_API.md`, sekcja 4.3). Decyzje architektoniczne: ADR-040 i ADR-041 w `docs/DECISIONS.md`. Kontrakt backendu: `docs/MODEL_API.md` (ADR-021 do ADR-026) oraz kod routerów i schematów.

## 1. Zasady pracy

1. Obowiązują reguły z `CLAUDE.md`: kod, komentarze i logi po angielsku; interfejs i komunikaty błędów po polsku; zero emoji; komentarze tylko przy nietrywialnej logice; nie instalować bibliotek bez zgody; przed dodaniem pliku lub pola sprawdzić, czy podobny element już istnieje.
2. Jeden krok to jeden commit. Przed implementacją kroku należy przedstawić plan (pliki, funkcje, pytania) i poczekać na akceptację. Poza zakres kroku nie wychodzimy.
3. Nie wymyślamy pól ani endpointów. Jeżeli makieta wymaga danych, których API nie zwraca, to jest to zmiana backendu opisana w sekcji 4 i wykonywana w osobnym kroku (B1, B2), a nie obejście w kodzie frontendu.
4. Makiety (`docs/mockups/`) są wzorem układu, hierarchii i stylu. Dane w makietach są przykładowe. Tam, gdzie makieta rozmija się z API, obowiązuje API (sekcja 5), a rozbieżności są wymienione przy opisie ekranu.
5. Po każdym kroku: `npm run build`, `npm run lint` i `npm test` (od kroku F1) muszą przechodzić bez błędów i ostrzeżeń. Kroki backendowe: `pytest -v` oraz `ruff check . && ruff format --check .`.
6. Sekretów (`.env`, `JWT_SECRET_KEY`, klucz Fernet, hasła) nie odczytujemy, nie wypisujemy i nie wklejamy do czatu ani do repozytorium.

## 2. Materiały referencyjne

Katalog `docs/mockups/` zawiera wersję 1 makiet (ciemny motyw, paleta `zinc`, menu boczne):

| Plik (`png/` i `html/`) | Ekran | Trasa |
|---|---|---|
| `dashboard` | Dashboard jakości danych | `/dashboard` |
| `connections` | Bazy danych | `/connections` |
| `rules` | Katalog reguł z formularzem nowej reguły | `/rules` |
| `executions` | Historia wykonań ze szczegółami | `/executions` |
| `profiling` | Profilowanie danych | `/profiling` |
| `notifications` | Powiadomienia | `/notifications` |

Warianty stanów: `rules_custom_sql`, `rules_foreign_key` (formularz reguły), `profiling_queued` (zadanie w kolejce), `notifications_unread` (filtr nieprzeczytanych). Wynik udanego i nieudanego testu połączenia widać na obu kartach w `connections`. Pliki `html/` są statycznymi zrzutami DOM (do odczytu stylów); nie są kodem do skopiowania do aplikacji.

Brak makiet dla: logowania, zarządzania użytkownikami, edycji i usuwania reguły oraz okien potwierdzenia. Te elementy implementujemy zgodnie z opisem w sekcji 8 i w stylu pozostałych ekranów.

## 3. Stan wyjściowy

- `frontend/` jest szablonem Vite: `App.tsx` z licznikiem, `package.json` z `axios`, `chart.js`, `react-chartjs-2`, `react` 19, `vite`, `typescript`, `eslint`. Brak Tailwind CSS, Recharts i routera.
- Backend jest kompletny względem kroków 1 do 12 z `docs/MODEL_API.md` (gałąź `feature/model-api`) i obsługuje CORS dla `http://localhost:5173`. Aplikację frontendu należy otwierać pod `localhost`, nie pod `127.0.0.1`.
- Do ręcznej weryfikacji potrzebne są: uruchomione `docker-compose up -d`, API (`uvicorn main:app --reload`), worker Celery (`--pool=solo`), Celery Beat, konto administratora (`python create_admin.py --email ...`) i co najmniej jedna baza źródłowa PostgreSQL z danymi. Skryptów generujących dane nie dodajemy bez uzgodnienia (ADR-019).

## 4. Zmiany w backendzie wymagane przez frontend

Zgodnie z zasadą „najpierw model danych i API, potem implementacja” poniższe zmiany wykonujemy przed ekranami, które z nich korzystają. Obie są rozszerzeniami wstecznie zgodnymi i nie wymagają migracji (dane pochodne).

### B1. Ostatnie wykonanie w liście reguł

**Problem.** Dashboard („Reguły wymagające uwagi”) i katalog reguł („Ostatni wynik”) potrzebują ostatniego wykonania każdej reguły. `GET /rules/` zwraca same definicje, a pobieranie historii osobno dla każdej reguły dałoby N+1 żądań.

**Zmiana.**
- Nowy schemat `ValidationRuleListItem(ValidationRuleResponse)` z polem `last_execution: RuleExecutionHistoryResponse | None` (ostatnie wykonanie dowolnego statusu według `execution_time DESC, id DESC`; `null`, gdy reguła nigdy nie była uruchomiona).
- `GET /rules/` używa `response_model=list[ValidationRuleListItem]`. `GET /rules/{id}`, `POST /rules/` i `PATCH /rules/{id}` bez zmian.
- Implementacja jednym zapytaniem (funkcja okna `row_number() OVER (PARTITION BY rule_id ORDER BY execution_time DESC, id DESC)` lub `DISTINCT ON`), bez pętli po regułach. Istniejący indeks `ix_rule_execution_history_rule_time` obsługuje to zapytanie.

**Testy.** Reguła bez wykonań daje `null`; przy wykonaniach `success` a potem `error` zwracane jest to drugie; filtry `database_id`, `table`, `dimension`, `is_active` działają jak dotychczas; stała liczba zapytań SQL niezależnie od liczby reguł.

**Dokumentacja.** Opis `GET /rules/` w `docs/MODEL_API.md` oraz ADR-041.

### B2. Agregacja trendu DQS

**Problem.** `GET /connections/{id}/dqs/trend` zwraca migawkę po każdym wykonaniu reguły. Przy harmonogramach co minutę zakres 90 dni daje dziesiątki tysięcy punktów, których wykres i tak nie pokaże. Bez parametru `from` endpoint zwraca całą historię.

**Zmiana.**
- Opcjonalny parametr `bucket: Literal["hour", "day"] | None = None`. Bez niego odpowiedź jest identyczna jak dotychczas.
- Z parametrem: dla każdego przedziału (`date_trunc` na czasie UTC) zwracana jest ostatnia migawka (`computed_at DESC, id DESC`), a wynik jest posortowany rosnąco. `computed_at` pozostaje czasem tej migawki, a nie początkiem przedziału.
- Do `DqsSnapshotResponse` dochodzi pole `dqs_min: float | None = None`, wypełniane tylko przy `bucket` (minimalne DQS w przedziale). Dzięki niemu wykres nie ukrywa chwilowego spadku poniżej progu, który wystąpił w środku doby.
- Nieprawidłowa wartość `bucket` daje 422 (walidacja `Literal`).

**Mapowanie po stronie frontendu.** 7 dni: `bucket=hour`; 30 i 90 dni: `bucket=day`. Zawsze przekazywany jest `from`.

**Testy.** Grupowanie po dniu i po godzinie, wybór ostatniej migawki, `dqs_min`, brak zmiany bez `bucket`, współdziałanie z `from` i `to`, 422 dla nieznanego `bucket`.

**Dokumentacja.** Opis endpointu w `docs/MODEL_API.md` oraz ADR-041.

### B3. Webhook (dostarczanie powiadomień)

Kanały webhook, dostawy, ponowienia i pole `deliveries` w `GET /notifications/` (ADR-046, ADR-048, krok 13 w `docs/MODEL_API.md`, sekcja 4.3). Z tych endpointów korzysta krok F12.

## 5. Kontrakt API (zweryfikowany z kodem `feature/model-api`)

### 5.1 Konwencje

- Adres: zmienna `VITE_API_URL` (domyślnie `http://127.0.0.1:8000`).
- **Wartości enumeracji są małymi literami**: `rule_type` = `built_in | custom_sql`; `check_type` = `null_check | duplicate | regex | range | foreign_key`; `dimension` = `completeness | uniqueness | consistency | format`; `status` = `success | failed | error`; `trigger` = `manual | scheduled`; rola = `admin | steward | viewer`; `kind` powiadomienia = `dqs_below_threshold | rule_failed | statistical_outlier`. Klucz `anomalies_by_category` dla reguł własnego SQL to `custom_sql`.
- **Ułamki, nie procenty**: `dqs`, `dimension_scores`, `score`, `anomaly_ratio`, `max_anomaly_ratio`, `dqs_alert_threshold` mają wartości 0 do 1. Interfejs pokazuje procenty z polskim przecinkiem; pola formularzy przyjmują procenty i dzielą przez 100 przy wysyłce.
- **Czas to UTC bez znacznika strefy** (np. `2026-12-14T13:02:00`). Parsowanie: dopisać `Z`, jeśli łańcuch nie ma strefy. Parametry `from` i `to` wysyłamy jako `toISOString()`. Wyświetlanie w strefie przeglądarki.
- `target_table` jest zapisywane z prefiksem schematu (`public.customers`). Prefiks `public.` można ukrywać wyłącznie w wyświetlaniu.
- Błędy mają postać `{"detail": ...}`. `detail` jest łańcuchem albo tablicą obiektów FastAPI (`loc`, `msg`, `type`), w której `msg` zaczyna się od angielskiego prefiksu `Value error, `; klient usuwa prefiks i łączy komunikaty. Kody: 401 („Wymagane zalogowanie (brak, nieprawidłowy lub wygasły token).” lub „Nieprawidłowy e-mail lub hasło.” przy logowaniu), 403 („Brak uprawnień do tej operacji.”), 404, 409 (zajęty e-mail, ostatni aktywny administrator), 422 (walidacja), 502 (baza źródłowa niedostępna, komunikat po polsku).
- Token JWT (HS256) ważny 60 minut, bez odświeżania. Po wygaśnięciu (401) następuje wylogowanie i powrót do logowania.

### 5.2 Role

- Każdy zalogowany użytkownik: odczyt połączeń, reguł, historii, dashboardu i powiadomień.
- `admin` i `steward`: tworzenie, edycja, usuwanie i uruchamianie reguł; `POST /connections/{id}/test`; `GET /connections/{id}/schema`; profilowanie (zlecanie i odczyt); `POST /notifications/{id}/ack`.
- `admin` i `steward`: także `POST /deliveries/{id}/retry` (ponowienie nieudanej dostawy webhookiem).
- Tylko `admin`: `POST`, `PATCH`, `DELETE /connections`; `/users/`; kanały webhook (`/connections/{id}/channels`, `/channels/{id}`, wiadomość testowa).
- Interfejs ukrywa niedostępne akcje, ale nie zastępuje autoryzacji backendu. Błąd 403 jest zawsze obsługiwany.

### 5.3 Endpointy

| Metoda i ścieżka | Rola | Parametry | Odpowiedź |
|---|---|---|---|
| `POST /auth/login` | publiczny | formularz `application/x-www-form-urlencoded`: `username` (e-mail), `password` | `{access_token, token_type}` |
| `GET /auth/me` | zalogowany | | `{id, email, role, is_active, created_at}` |
| `GET /users/` | admin | brak | lista użytkowników |
| `POST /users/` | admin | `{email, password (min. 8), role}` | użytkownik |
| `PATCH /users/{id}` | admin | `{role?, is_active?, password?}` | użytkownik; 409 dla ostatniego aktywnego administratora |
| `GET /connections/` | zalogowany | `skip`, `limit` (domyślnie 100) | `[{id, name, connection_uri (hasło zamaskowane), dqs_alert_threshold (0 do 1 lub null), created_at}]` |
| `POST /connections/` | admin | `{name, connection_uri, dqs_alert_threshold?}` | połączenie; 422 dla URI innego niż `postgresql` |
| `PATCH /connections/{id}` | admin | `{name?, dqs_alert_threshold?}` (`null` wyłącza alert; URI jest niezmienne) | połączenie |
| `DELETE /connections/{id}` | admin | | `{status, message}`; usuwa także reguły |
| `POST /connections/{id}/test` | steward, admin | | `{connection_id, ok, message, server_version, duration_ms}` (niedostępne źródło to `ok: false`, nie błąd HTTP) |
| `GET /connections/{id}/schema` | steward, admin | | `{connection_id, tables: [{schema_name, name, qualified_name, table_type, columns: [{name, data_type}]}]}`; 502, gdy źródło nie odpowiada |
| `GET /rules/` | zalogowany | `database_id`, `table`, `dimension`, `is_active`, `skip`, `limit` (domyślnie 100, bez górnego limitu) | lista reguł z `last_execution` (ostatnie wykonanie dowolnego statusu albo `null`) |
| `POST /rules/` | steward, admin | patrz 5.4 | reguła |
| `GET /rules/{id}` | zalogowany | | reguła |
| `PATCH /rules/{id}` | steward, admin | tylko `name, description, dimension, max_anomaly_ratio, weight, interval_minutes, is_active`; inne pola dają 422 | reguła |
| `DELETE /rules/{id}` | steward, admin | | potwierdzenie |
| `POST /rules/{id}/execute` | steward, admin | | `{status: "queued", message, task_id}`; brak endpointu statusu zadania |
| `GET /rules/{id}/history` | zalogowany | `limit` (1 do 500), `offset`, `from`, `to` (`to` oznacza `execution_time <=`) | wykonania od najnowszego |
| `GET /connections/{id}/dashboard` | zalogowany | | patrz 5.5 |
| `GET /connections/{id}/dqs/trend` | zalogowany | `from`, `to`, `bucket` (`hour` lub `day`) | `[{computed_at, dqs, dimension_scores, dqs_min}]` rosnąco po czasie; `dqs_min` tylko przy `bucket`, inaczej `null` |
| `GET /connections/{id}/quality` | zalogowany | `level=table\|column` | `[{target_table, target_column, score (może być null), rules_total, rules_scored, failed_rules, anomaly_count}]` |
| `GET /connections/{id}/executions` | zalogowany | `status`, `rule_id`, `from`, `to`, `limit` (1 do 500, domyślnie 50), `offset` | `{total, items: [wykonanie + rule_name, rule_type, check_type, dimension, target_table, target_column]}` |
| `POST /connections/{id}/profiling` | steward, admin | `{table (np. "public.customers"), column?}` | `{status, task_id, target_table, target_column}`; 422 przy literówce, 502 przy niedostępnym źródle |
| `GET /connections/{id}/profiling` | steward, admin | `table`, `column` | najnowszy wynik dla każdej kolumny (patrz 5.5) |
| `GET /notifications/` | zalogowany | `database_id`, `unread` (`true` niepotwierdzone, `false` potwierdzone), `limit` (1 do 500, domyślnie 50), `offset` | lista od najnowszych; każde powiadomienie ma `deliveries: [{id, channel_id, channel_label, status (pending, sent, failed), attempts, last_attempt_at, error_message}]` (pusta lista bez kanałów) |
| `POST /notifications/{id}/ack` | steward, admin | | powiadomienie z `acknowledged_at` |
| `POST /deliveries/{id}/retry` | steward, admin | | dostawa (`status: pending`, `attempts: 0`); 409 („Ponowić można tylko dostawę, która się nie powiodła.”), gdy status nie jest `failed`; 503 z komunikatem po polsku, gdy kolejka jest niedostępna (dostawa pozostaje `failed`) |
| `GET /connections/{id}/channels` | admin | | `[{id, database_id, channel_type (webhook), url_label (schemat i host), kinds, is_active, created_at}]`; pełny adres i sekret nigdy nie są zwracane |
| `POST /connections/{id}/channels` | admin | `{url, secret (16 do 256 znaków), kinds (co najmniej jeden), is_active?}` | kanał; 422 dla adresu lokalnego lub prywatnego (ochrona SSRF) |
| `PATCH /channels/{id}` | admin | `{url?, secret?, kinds?, is_active?}`; pominięty lub pusty `secret` zachowuje obecny | kanał |
| `DELETE /channels/{id}` | admin | | `{status, message}`; usuwa też historię dostaw kanału |
| `POST /channels/{id}/test` | admin | | `{channel_id, ok, message, status_code, duration_ms}` (nieudana wysyłka to `ok: false`, nie błąd HTTP) |

### 5.4 Tworzenie reguły (`POST /rules/`)

Pola wspólne: `database_id`, `name` (1 do 100 znaków), `description?`, `rule_type`, `target_table` (nazwa z `qualified_name` schematu), `max_anomaly_ratio` (0 do 1, domyślnie 0), `weight` (większa od 0, domyślnie 1), `interval_minutes` (całkowita większa od 0 albo `null`, czyli tylko ręcznie), `is_active`, `dimension?`.

- `built_in`: wymagane `check_type` i `target_column`; `custom_sql` i `total_sql` niedozwolone. `dimension` pominięty oznacza wartość domyślną: `null_check` to `completeness`, `duplicate` to `uniqueness`, `regex` to `format`, `range` to `format`, `foreign_key` to `consistency`.
  - `parameters` dla `regex`: `{pattern}` (1 do 1000 znaków); dla `range`: `{min?, max?}` z co najmniej jedną granicą i `min <= max`; dla `foreign_key`: `{ref_table, ref_column}`; dla `null_check` i `duplicate`: `{}`.
- `custom_sql`: wymagane `custom_sql` (zapytanie zliczające anomalie) i `dimension`; opcjonalne `total_sql` (mianownik, domyślnie `COUNT(*)` z `target_table`); `check_type`, `target_column` i `parameters` niedozwolone.

### 5.5 Odpowiedzi dashboardu, wykonań i profilowania

- Wykonanie: `{id, rule_id, execution_time, status, trigger, anomaly_count, rows_scanned, duration_ms, anomaly_ratio, zscore, is_outlier, error_message}`. Dla `error` pola liczbowe są `null`. `zscore` bywa `null` także wtedy, gdy `is_outlier` jest `true` (stała historia, odchylenie równe zero).
- Dashboard: `{connection_id, dqs (null, gdy brak wyników), dimension_scores (klucze tylko dla wymiarów, które mają wynik), rules_total (aktywne reguły), rules_scored, status_counts: {success, failed, error, never_run}, anomalies_by_category, last_execution_time}`.
- Profilowanie: `{id, target_table, target_column, profiled_at, row_count, null_count, distinct_count, min_value, max_value (łańcuchy lub null), value_distribution: [{value, count}] (10 najczęstszych wartości niepustych), duration_ms}`. Brak pola statusu zadania (ADR-038), więc interfejs odpytuje endpoint.
- Powiadomienie: `{id, database_id, rule_id (może być null), kind, message (po polsku, generowany przez backend), created_at, acknowledged_at}`.

### 5.6 Detekcja statystyczna (ADR-039)

Z-score jest liczony względem co najwyżej 20 poprzednich wykonań reguły (bez statusu `error` i bez `anomaly_ratio`), przy co najmniej 5 takich wykonaniach, z użyciem odchylenia standardowego próby (`n - 1`). Wykonanie jest odchyleniem (`is_outlier`), gdy `z > 3`; alarmuje wyłącznie wzrost odsetka anomalii. Powiadomienie `rule_failed` powstaje przy przejściu w `failed`, a `dqs_below_threshold` przy przekroczeniu progu w dół.

## 6. Architektura frontendu

### 6.1 Struktura `frontend/src`

```
main.tsx, App.tsx              router i dostawcy kontekstu
api/                           client.ts, types.ts, auth.ts, connections.ts, rules.ts,
                               dashboard.ts, profiling.ts, notifications.ts, channels.ts, users.ts
auth/                          tokenStorage.ts, AuthContext.tsx, RequireAuth.tsx, RequireRole.tsx
context/                       ConnectionContext.tsx
hooks/                         useResource.ts, usePolling.ts, useUnreadCount.ts
lib/                           format.ts, dates.ts, plural.ts, stats.ts, labels.ts, errors.ts, channels.ts,
                               layout.ts, notifications.ts i pozostałe pomocniki ekranów (+ *.test.ts)
components/layout/             AppShell.tsx, Sidebar.tsx, PageHeader.tsx
components/ui/                 Card, Button, Input, Select, SegmentedControl, ProgressBar,
                               StatusBadge, Tag, DataTable, EmptyState, ErrorState, Skeleton,
                               InlineAlert, ConfirmDialog
components/charts/             TrendChart.tsx, ControlChart.tsx (Recharts)
pages/                         LoginPage, DashboardPage, ConnectionsPage, RulesPage (+ RuleForm),
                               ExecutionsPage, ProfilingPage, NotificationsPage, UsersPage,
                               ForbiddenPage, NotFoundPage
```

Pliki w `api/` zawierają wyłącznie typowane funkcje wywołujące endpointy (bez logiki widoku). `api/types.ts` jest jedynym miejscem definicji DTO i unii typów dla enumeracji (małe litery, jak w API).

### 6.2 Trasy

`/login`; `/` przekierowuje na `/dashboard`; `/dashboard`, `/connections`, `/rules`, `/executions`, `/notifications` dla zalogowanych; `/profiling` dla `steward` i `admin`; `/users` dla `admin`. Brak uprawnień do trasy renderuje `ForbiddenPage` („Brak uprawnień do tej strony.”). Filtry list i paginacja są w parametrach adresu (`useSearchParams`), żeby widok można było odświeżyć i udostępnić.

### 6.3 Uwierzytelnianie

- Token w `sessionStorage` pod kluczem `dqm.token` (odczyt i zapis w `try/catch`). Zamknięcie karty kończy sesję.
- Klient Axios (`api/client.ts`): `baseURL` z `VITE_API_URL`, timeout 30 s, nagłówek `Authorization: Bearer` z interceptora żądań. Interceptor odpowiedzi przy 401 (poza `POST /auth/login`) czyści token i przekierowuje na `/login?next=<ścieżka>`.
- `normalizeError(error): ApiError {status, message}` zamienia wszystkie błędy (HTTP, sieć, anulowanie) w jeden typ z komunikatem po polsku. Brak odpowiedzi serwera: „Brak połączenia z serwerem API.”.

### 6.4 Stan i pobieranie danych

- Bez TanStack Query i bez globalnego magazynu stanu (ADR-040). `useResource(fetcher, deps)` zwraca `{data, error, loading, reload}` i anuluje nieaktualne żądania (`AbortController`). `usePolling(task, {intervalMs, timeoutMs})` obsługuje odpytywanie z limitem czasu i sprzątaniem przy odmontowaniu.
- `ConnectionContext`: lista źródeł, wybrane źródło (`selectedId`, zapis w `sessionStorage` pod `dqm.connectionId`, wartość nieistniejąca zastępowana pierwszym źródłem), `reload()`. Wszystkie ekrany poza `/connections` i `/users` pracują na wybranym źródle. Brak źródeł: stan pusty („Dodaj pierwsze połączenie” dla administratora, informacja dla pozostałych).
- `useUnreadCount()` pobiera `GET /notifications/?database_id=<id>&unread=true&limit=100` co 60 s i po każdym potwierdzeniu; wartość powyżej 99 wyświetlana jako „99+”. Odznaka w menu bocznym.
- Nazwy reguł w powiadomieniach i cele kluczy obcych w historii łączone są po stronie klienta z listą reguł źródła (`GET /rules/?database_id=<id>&limit=500`).

### 6.5 Formaty i funkcje pomocnicze (`lib/`, z testami Vitest)

- `formatPercent(fraction, digits)`: `Intl.NumberFormat('pl-PL', style: 'percent')`; DQS i wyniki zbiorcze 1 miejsce po przecinku, progi i odsetki anomalii 2 miejsca („93,8%”, „1,00%”).
- `formatInt(n)`: `useGrouping: 'always'` (w `pl-PL` domyślnie liczby czterocyfrowe nie są grupowane, a makieta pokazuje „6 540”); separator to spacja niełamliwa.
- `formatZ(z)`: dwa miejsca po przecinku dla |z| < 10, jedno od 10 w górę; minus jako U+2212, pomijany, gdy wartość zaokrągla się do zera („−0,40”, „1,12”, „16,0”, „−12,3”, „0,00” dla −0,001); brak wartości to „—”. `formatDuration(ms)`: „412 ms”, „30 012 ms”.
- `formatDateTime`, `formatTime`, `formatDate` (`pl-PL`, strefa przeglądarki): „14.12.2026, 14:02”, „14:02:00”, „14.12.2026”. `parseApiDate` dopisuje `Z` do czasu bez strefy.
- `pluralPl(n, one, few, many)`: „1 reguła”, „2 reguły”, „5 reguł”, „12 reguł”, „22 reguły” (formy `few` dla końcówek 2 do 4 z wyjątkiem 12 do 14).
- `stats.ts`: średnia i odchylenie standardowe próby (`n - 1`) dla panelu szczegółów wykonania (sekcja 8.6).
- `labels.ts`: mapy enumeracji na etykiety polskie oraz kody techniczne wyświetlane w kroju monospace (np. `regex` to „Format” i `REGEX`; `scheduled` to `SCHEDULED`).
- `errors.ts`: normalizacja błędów (5.1) wraz z testami dla łańcucha, tablicy `detail` i błędu sieci.

## 7. System wizualny (wersja 1, ADR-007)

Ciemny motyw, paleta `zinc` z akcentem `sky`. Tokeny w Tailwind:

| Rola | Klasa (wartość) |
|---|---|
| Tło strony | `bg-zinc-950` (#09090b) |
| Karta | `bg-zinc-900` (#18181b), `border border-zinc-800` (#27272a), `rounded-xl`, `p-5` |
| Karta przeczytana lub nieaktywna | `bg-zinc-900/60` (ok. #111113) |
| Tekst podstawowy / nagłówki | `text-zinc-200` (#e4e4e7) / `text-zinc-50` (#fafafa) |
| Tekst pomocniczy | `text-zinc-400` (#a1a1aa) |
| Akcent, wykresy, paski | `sky-400` (#38bdf8); linki `sky-300` (#7dd3fc), hover `sky-200` |
| Sukces (`success`) | tło `teal-400/12`, tekst `teal-300`, pasek `teal-400` |
| Niezaliczona (`failed`) | tło `orange-400/12`, tekst `orange-300`, pasek `orange-400` |
| Błąd wykonania (`error`) | tło `rose-400/12`, tekst `rose-300`, pasek `rose-400` |
| Brak wyniku | `zinc-600` (#52525b), etykieta „brak” lub „nieuruchomiona” |
| Pola i przyciski | `border-zinc-700` (#3f3f46), `rounded-lg`, wysokość min. 40 px |
| Znaczniki (chipy) | `rounded-md`, `text-[11px] font-semibold`, `px-1.5 py-0.5` |
| Fokus | `focus-visible:outline-2 outline-sky-400 outline-offset-2` |

Typografia: `Inter` (interfejs) i `JetBrains Mono` (identyfikatory, adresy URI, SQL, kody enumeracji), ładowane przez `<link>` do Google Fonts w `index.html`. Tytuł strony 26 px/600 (`tracking-tight`), wartość KPI 40 px/600, tytuł karty 15 px/600, treść 13 do 14 px, etykiety 12 px/500 w `zinc-400`. Liczby w tabelach z `tabular-nums`.

Układ: menu boczne 232 px (`border-r border-zinc-800`), treść `px-8 py-7`, odstępy między sekcjami 20 px, siatki `gap-4`. Poniżej 1280 px siatki 4-kolumnowe przechodzą na 2 kolumny, poniżej 1024 px sekcje układają się w jedną kolumnę, a menu boczne nad treścią (jak w makiecie). Docelowa szerokość odniesienia: 1440 px.

Reguły stosowania koloru: wartość DQS, wymiaru lub tabeli poniżej progu alertu źródła jest pomarańczowa (`orange-300`, pasek `orange-400`); gdy próg jest `null`, nic nie jest oznaczane. Kolor nigdy nie jest jedynym nośnikiem informacji (znaczniki mają tekst).

Wykresy tylko w Recharts (ADR-006): `TrendChart` i `ControlChart`. Paski postępu, paski statusów, mini-paski NULL i słupki rozkładów są elementami HTML/CSS (`div` z szerokością w procentach), bez biblioteki wykresów.

## 8. Ekrany

Wspólne dla wszystkich ekranów: stan ładowania (szkielety `Skeleton`), stan pusty z podpowiedzią działania, stan błędu z przyciskiem „Spróbuj ponownie” (komunikat z `ApiError`), akcje dostępne tylko dla roli uprawnionej, komunikaty po polsku. Nagłówek strony: nazwa źródła (mono, `zinc-400`) nad tytułem.

### 8.1 Logowanie (`/login`, bez makiety)

Karta o szerokości ok. 360 px wyśrodkowana na `bg-zinc-950`: logo i nazwa, pola „Adres e-mail” i „Hasło”, przycisk „Zaloguj się”. Błąd z API (np. „Nieprawidłowy e-mail lub hasło.”) pod formularzem w `InlineAlert`. Po sukcesie przejście na `next` lub `/dashboard`. Zalogowany użytkownik wchodzący na `/login` jest przekierowywany na `/dashboard`.

### 8.2 Menu boczne i powłoka (wszystkie ekrany)

Zgodnie z `dashboard.png`: logo i podpis „Data Quality / Monitor”, etykieta „BAZA DANYCH” z listą wyboru źródeł, pozycje: Dashboard, Bazy danych, Katalog reguł, Historia wykonań, Profilowanie (`steward`, `admin`), Powiadomienia (z odznaką nieprzeczytanych), Użytkownicy (`admin`). Aktywna pozycja: `bg-zinc-800 text-zinc-50 font-medium`. Dół: awatar z inicjałami, e-mail, „Rola: STEWARD” (kod roli wielkimi literami) i przycisk „Wyloguj”.

### 8.3 Dashboard (`/dashboard`, `dashboard.png`)

Dane: `GET .../dashboard`, `GET .../dqs/trend?from=&bucket=`, `GET .../quality?level=`, `GET /rules/?database_id=&limit=500`, `GET .../executions?limit=5`, licznik nieprzeczytanych z kontekstu.

- Nagłówek: nazwa i zamaskowany URI źródła, tytuł „Dashboard jakości danych”, „Ostatnie wykonanie: <czas>” (`last_execution_time`), przycisk „Odśwież” (przeładowuje wszystkie karty).
- Cztery karty KPI: (1) Data Quality Score: duża wartość, pasek z pionową kreską progu, podpis „Próg alertu: 90,0%” albo „Alert DQS wyłączony”; (2) „Reguły z wynikiem”: `rules_scored / rules_total` oraz podpis z `status_counts` („1 reguła z błędem, 1 nieuruchomiona”); (3) „Status ostatnich wykonań”: segmentowy pasek proporcjonalny do `success`, `failed`, `error`, `never_run` i legenda z liczbami; (4) „Nieprzeczytane powiadomienia” z linkiem do `/notifications`.
- Cztery karty wymiarów (Kompletność, Unikalność, Spójność, Formaty): wartość z `dimension_scores`, liczba reguł z listy reguł (aktywne reguły danego wymiaru, forma liczby z `pluralPl`). Brak klucza w `dimension_scores` to „—” i pusty pasek.
- „Trend DQS” (2/3 szerokości): przełącznik 7, 30, 90 dni (domyślnie 30), wykres Recharts `AreaChart` (linia `sky-400`, wypełnienie 10%), pozioma przerywana linia progu (`ReferenceLine`), oś Y od najbliższej wielokrotności 5 pp poniżej minimum danych i progu (minimum 0) do 100%. Punkt pomarańczowy z dymkiem „27.11 · 88,7% · alert DQS_BELOW_THRESHOLD” w każdym miejscu, gdzie `dqs` spada poniżej progu po wartości na lub powyżej progu (zgodnie z ADR-039); `dqs_min` uwzględniany przy wykrywaniu przekroczenia. Legenda: „DQS (DqsSnapshot)” i „Próg alertu”. Tooltip z datą i wartością.
- „Kategorie błędów” (1/3): wiersze z `anomalies_by_category` posortowane malejąco: etykieta polska, kod monospace, liczba, pasek względem maksimum; suma „893 anomalie” (forma przez `pluralPl`).
- „Wyniki per tabela” z przełącznikiem „Tabele” i „Kolumny” (`quality?level=`): kolumny Tabela (mono, z prefiksem schematu), Wynik (wartość i pasek; `score` równe `null` to „—”), Reguły (`rules_scored / rules_total`), Nieudane (`failed_rules`, pomarańczowe, gdy większe od zera), Anomalie. W trybie „Kolumny” pierwsza kolumna to `tabela.kolumna`.
- „Reguły wymagające uwagi” (1/3): reguły, których `last_execution.status` to `failed` lub `error`, od najnowszych, maksymalnie 5. Wiersz: nazwa, `StatusBadge`, podpis `kolumna · 6,30% przy progu 1,00%` (dla `is_outlier` dopisek `· z = 16,0`) albo `tabela · <error_message>` dla `error`. Link „Otwórz katalog reguł →”. Pusta lista: „Brak reguł wymagających uwagi.”.
- „Ostatnie wykonania” (5 wierszy): Czas, Reguła, Cel, Wyzwalacz, Status, Anomalie (`268 / 6 540`), Odsetek; link „Cała historia →”.

Rozbieżności względem makiety: wartości liczbowe są przykładowe; kody w znacznikach (`SUCCESS`, `NULL_CHECK` itd.) to wartości małoliterowe z API wyświetlane wielkimi literami.

### 8.4 Bazy danych (`/connections`, `connections.png`)

Dane: `GET /connections/`, dla każdego źródła `GET .../dashboard` (kilka źródeł, więc osobne żądania są akceptowalne).

- Karta źródła: nazwa, URI (mono, zamaskowane hasło), po prawej duże DQS (pomarańczowe poniżej progu), pod spodem „DQS”; znaczniki: „Próg alertu DQS: 90,0%” lub „Alert DQS wyłączony”, „20 reguł · 18 z wynikiem”, „Dodano 02.12.2026”.
- Wynik testu połączenia (po kliknięciu „Testuj połączenie”, `steward` i `admin`): zielony pasek „Połączenie działa · PostgreSQL 15.8 · 42 ms” (`server_version`, `duration_ms`) albo czerwony z komunikatem `message` przy `ok: false`.
- Przyciski: „Testuj połączenie”, „Dashboard” (wybiera źródło i przechodzi na `/dashboard`), „Profilowanie” (`steward`, `admin`), „Edytuj nazwę i próg” (`admin`; edycja w karcie, `PATCH`; puste pole progu to `null`, wartość w procentach 0 do 100), „Usuń” (`admin`; `ConfirmDialog`: „Usunięcie połączenia usuwa również jego reguły i historię wykonań.”).
- Panel „Nowe połączenie” (tylko `admin`; pozostałe role widzą informację „Dodawanie i usuwanie połączeń: rola ADMIN”): Nazwa, Adres URI PostgreSQL, Próg alertu DQS (%), przyciski „Zapisz połączenie” i „Wyczyść”. Teksty pomocnicze z makiety (szyfrowanie Fernet, niezmienność URI, puste pole wyłącza alert, konto z uprawnieniem `SELECT` i skrypt `docs/source_readonly_role.sql`). Po zapisie: odświeżenie `ConnectionContext`.

### 8.5 Katalog reguł (`/rules`, `rules.png`, `rules_custom_sql.png`, `rules_foreign_key.png`)

Dane: `GET /rules/?database_id=&limit=500`, filtrowanie po stronie klienta (dzięki temu znany jest licznik „8 z 20 reguł”), `GET .../schema` do formularza (`steward`, `admin`).

- Filtry: Tabela (unikalne `target_table` z listy), Wymiar, Aktywność (domyślnie „Aktywne”; „Nieaktywne”, „Wszystkie”); wartości w parametrach adresu. Licznik „8 z 20 reguł”.
- Tabela: Reguła (nazwa; nieaktywna z dopiskiem „nieaktywna”), Cel (mono: tabela w pierwszym wierszu, `.kolumna` w drugim, bez prefiksu `public.`, pełna nazwa w `title`), Kontrola (kod mono), Wymiar (polska etykieta), „Próg · waga” (`1,00% · 2,0`), Harmonogram („co 15 min” albo „tylko ręcznie”), Ostatni wynik (`StatusBadge` z `last_execution`, „brak” przy `null`; `title` z odsetkiem i liczbą anomalii), przycisk „Uruchom”. Kliknięcie nazwy reguły otwiera tryb edycji w panelu po prawej. Parametr `highlight=<id>` przewija do reguły i podświetla wiersz.
- Przycisk „Uruchom” (`steward`, `admin`): `POST /rules/{id}/execute`, przycisk przechodzi w stan „W kolejce…” i jest zablokowany; co 2 s odczyt `GET /rules/{id}/history?limit=1`, aż pojawi się wykonanie o `id` większym niż dotychczasowe (`last_execution.id`, 0 przy braku); wtedy odświeżenie wiersza. Po 30 s: „Zadanie zostało zakolejkowane, ale wynik nie pojawił się w ciągu 30 s. Sprawdź, czy worker Celery działa.” Region `aria-live="polite"` ogłasza wynik.
- Informacja pod tabelą (jak w makiecie): uruchomienie zwraca `queued`, wynik pojawia się po zakończeniu zadania Celery; edycja zmienia tylko nazwę, opis, wymiar, próg, wagę, interwał i aktywność.
- Panel „Nowa reguła” (`steward`, `admin`; widoczny stale po prawej, `sticky`): Nazwa; przełącznik „Wbudowana / Własne SQL”; dla wbudowanej Typ kontroli (etykiety „Braki wartości (NULL_CHECK)” itd.), Tabela i Kolumna z listy schematu (kolumny w formie „email · varchar”), parametry zależne od kontroli (regex: Wzorzec; range: Minimum i Maksimum; foreign_key: Tabela referencyjna i Kolumna referencyjna; null_check i duplicate: „Ta kontrola nie ma parametrów.”); dla własnego SQL: Tabela, pole „Zapytanie zliczające anomalie” (mono) i opcjonalny „Mianownik (opcjonalny total_sql)”; „Wymiar jakości” (domyślnie z typu kontroli, np. „Domyślnie: Formaty”; dla własnego SQL wymagany wybór); Próg (%), Waga, Co ile min (puste to „tylko ręcznie”), pole wyboru „Reguła aktywna”, przycisk „Utwórz regułę”. Błędy 422 wyświetlane pod formularzem. Po sukcesie: wyczyszczenie formularza i odświeżenie listy.
- Tryb edycji (poza makietą): ten sam panel pokazuje tylko pola edytowalne z `PATCH` (definicja kontroli wyświetlana tylko do odczytu), przycisk „Zapisz zmiany” i „Usuń regułę” z `ConfirmDialog`.
- Wstępne wypełnienie z profilowania: parametry `newRule=1&table=&column=` ustawiają Tabelę i Kolumnę.
- Użytkownik `viewer` widzi tabelę bez przycisków „Uruchom” i bez panelu formularza.

### 8.6 Historia wykonań (`/executions`, `executions.png`)

Dane: `GET .../executions` (paginacja po stronie serwera, 10 wierszy na stronę), `GET /rules/{rule_id}/history` dla panelu szczegółów.

- Filtry: Status (Wszystkie, SUCCESS, FAILED, ERROR), Od, Do (pola daty; `from` to początek, a `to` koniec wybranego dnia w strefie przeglądarki, wysyłane jako UTC), opcjonalny `rule_id` z adresu jako usuwalny znacznik „Reguła: <nazwa> ×”. Licznik „1–10 z 1 284” z `total`; przyciski „Poprzednie” i „Następne”.
- Tabela: Czas (godzina; pod nią data), Reguła i cel (nazwa, cel w mono; dla klucza obcego `orders.customer_id → customers.id` z parametrów reguły; dla własnego SQL `orders · CUSTOM_SQL`; przy `error` komunikat `error_message` w `rose-300`), Wyzwalacz, Status, Anomalie (`268 / 6 540` albo „—”), Odsetek, z-score (wartość lub „—”; przy `is_outlier` znacznik „ODCHYLENIE”), Czas skanu. Wybrany wiersz jest podświetlony i otwiera panel po prawej.
- Panel „Szczegóły wykonania · 14:02:00”: nazwa reguły, `REGEX · public.customers.email`, cztery kafle (Odsetek anomalii, z-score, Średnia (20 wyk.), Odch. standardowe w pp), wykres „Odsetek anomalii: 20 poprzednich wykonań i bieżące” (Recharts `LineChart`: linia poprzednich wykonań, wyróżniony punkt bieżący z etykietą, pozioma przerywana linia „próg reguły 1,00%”), objaśnienie „Odchylenie, gdy z > 3 względem 20 poprzednich wykonań bez statusu ERROR (minimum 5). Alarmuje tylko wzrost odsetka anomalii.” oraz, przy `is_outlier`, link „Powiadomienie STATISTICAL_OUTLIER →” (do `/notifications?rule_id=`).
- Obliczenia panelu po stronie klienta: pobrać `GET /rules/{rule_id}/history?to=<execution_time>&limit=40`, odrzucić wybrane wykonanie, wykonania ze statusem `error` i z `anomaly_ratio` równym `null`, wziąć 20 najnowszych, policzyć średnią i odchylenie standardowe próby. Przy mniej niż 5 wykonaniach kafle średniej i odchylenia pokazują „—”, a pod wykresem pojawia się „Za mało historii (minimum 5 wykonań).”. z-score pochodzi z API (`zscore`), nie jest liczony ponownie. Dla wykonania `error` panel pokazuje komunikat błędu zamiast wykresu.

### 8.7 Profilowanie (`/profiling`, `profiling.png`, `profiling_queued.png`; `steward`, `admin`)

Dane: `GET .../schema` (listy tabel i kolumn oraz typy), `POST` i `GET .../profiling`.

- Pasek sterowania: Tabela, Kolumna („Wszystkie kolumny” lub jedna), przycisk „Profiluj”, po prawej „Ostatni profil: 14.12.2026, 13:42 · 1,8 s” (najnowsze `profiled_at` i jego `duration_ms`). Nagłówek: „<źródło> · dostęp: STEWARD, ADMIN”.
- Po „Profiluj”: `POST`, przycisk zablokowany, komunikat „W kolejce · task 3f2a9c1e · odświeżanie co 3 s” (pierwsze 8 znaków `task_id`). Co 3 s `GET` z tymi samymi `table` i `column`, aż największe `profiled_at` będzie większe niż największe sprzed zlecenia (porównanie wartości z serwera, nie zegara klienta). Limit 60 s: „Profilowanie nie zakończyło się w ciągu 60 s. Sprawdź, czy worker Celery działa.”
- Tabela wyników: Kolumna (mono), Typ (ze schematu), Wiersze (`row_count`), Wartości NULL (udział procentowy i mini-pasek; pomarańczowe powyżej 5%), Unikalne (`distinct_count`), Minimum, Maksimum (mono, skracane z `title`). Kliknięcie wiersza wybiera kolumnę (podświetlenie).
- Panel „Rozkład wartości · 10 najczęstszych” dla wybranej kolumny (`tabela.kolumna`): słupki względem największej częstości, pod spodem „NULL: 87” (`null_count`) i „Pozostałe 204 wartości: 2 177” (liczba wartości: `distinct_count` minus długość rozkładu; liczba rekordów: `row_count - null_count` minus suma częstości rozkładu), link „Utwórz regułę dla tej kolumny →”.
- Stan pusty: „Ta tabela nie była jeszcze profilowana. Wybierz „Profiluj”.”.

### 8.8 Powiadomienia (`/notifications`, `notifications.png`, `notifications_unread.png`)

Dane: `GET /notifications/?database_id=&limit=100`, lista reguł do nazw.

- Przełącznik „Wszystkie” i „Nieprzeczytane (3)” (licznik z listy). Opcjonalny filtr `rule_id` z adresu.
- Karta powiadomienia: znacznik rodzaju (`statistical_outlier` to „Odchylenie statystyczne” w `sky-400`; `rule_failed` to „Reguła nie przeszła” w pomarańczowym; `dqs_below_threshold` to „DQS poniżej progu” w różowym) i kod mono, czas, `message` z API, link (`statistical_outlier` to „Wykonanie” → `/executions?rule_id=`; `rule_failed` to „Reguła” → `/rules?highlight=`; `dqs_below_threshold` to „Dashboard” → `/dashboard`), przycisk „Potwierdź” (`steward`, `admin`) albo „Potwierdzono <czas>”. Nieprzeczytane mają jaśniejsze obramowanie (`border-zinc-600`), przeczytane są przygaszone. Powiadomienie bez `rule_id` nie ma linku do reguły.
- „Potwierdź”: `POST .../ack`, aktualizacja karty z odpowiedzi, odświeżenie odznaki w menu.
- Dostarczanie (F12): karta powiadomienia z niepustym `deliveries` ma sekcję „Dostarczanie” (nagłówek `h2` w wyglądzie podpisu sekcji, bo strona ma tylko `h1`; cel fokusu z `tabIndex=-1`) z wierszem na każdą dostawę: stan słowem („Dostarczono”, „W kolejce”, „Nie udało się dostarczyć”) z symbolem (✓, …, !) i kolorem jako uzupełnieniem, „Webhook · <`channel_label`>”, liczba prób i czas ostatniej próby („3 próby · ostatnia próba 22.12.2026, 10:15”), przy porażce `error_message`. Bez żadnej próby dostawa `pending` ma opis „oczekuje na pierwszą próbę”, a `failed` (nie weszła do kolejki) „bez prób”. Powiadomienie bez dostaw nie ma tej sekcji. Przy dostawie `failed` role `steward` i `admin` widzą przycisk „Ponów”: `POST /deliveries/{id}/retry`, karta od razu pokazuje odpowiedź („W kolejce”), a fokus przechodzi na nagłówek „Dostarczanie” tej karty (przycisk znika); komunikat `aria-live` ogłasza ponowienie. Błąd jest wyświetlany w karcie z komunikatem z API; przy 409 (dostawa zmieniła stan, np. ponowił ją ktoś inny) lista jest dodatkowo pobierana ponownie, żeby karta pokazała aktualny stan, a przy 503 (kolejka niedostępna) dostawa pozostaje `failed` i można ponowić ją jeszcze raz. Po ponowieniu, a także przy wejściu na ekran, gdy wczytana lista zawiera dostawę `pending`, lista jest pobierana co 3 s (`usePolling`), aż żadna dostawa nie będzie `pending`; limit 120 s (trzy próby z przerwami 10 s i 60 s) kończy się komunikatem o workerze Celery. Bez dostaw w kolejce odpytywanie nie rusza.
- Panel „Kanały dostarczania” (tylko `admin`; pozostałe role nie widzą przycisku ani panelu i nie pobierają kanałów): panel boczny obok listy od 1440 px, poniżej pod listą (`SIDE_PANEL_LAYOUTS.notifications`). Przycisk w nagłówku „Kanały dostarczania · 2 webhooki” przewija panel do widoku i przenosi fokus na jego nagłówek (obok listy tylko fokus), zgodnie z ADR-042. Lista kanałów: „Webhook”, `url_label` (mono), stan „Aktywny” albo „Wyłączony”, rodzaje zdarzeń; akcje „Edytuj”, „Wyślij wiadomość testową” (wynik w `InlineAlert` z czasem) i „Usuń” (`ConfirmDialog`, błąd API zostaje w dialogu). Formularz: adres, sekret (pole hasła), rodzaje zdarzeń (nowy kanał domyślnie bez odchyleń statystycznych), „Aktywny”. API nie zwraca pełnego adresu ani sekretu, więc przy edycji oba pola są puste i puste oznacza „bez zmian”; wysyłane są tylko zmienione pola. Sekret i pełny adres istnieją tylko w stanie formularza (nie trafiają do adresu strony, `sessionStorage` ani logów). Otwarcie formularza przenosi fokus na jego nagłówek, a zapis, anulowanie i usunięcie kanału na nagłówek panelu (dialog oddałby fokus przyciskowi „Usuń” usuniętego kanału).
- Informacja pod listą: „Potwierdzanie: rola STEWARD lub ADMIN. Powiadomienia powstają przy zmianie stanu (pierwszy FAILED po SUCCESS, pierwszy spadek DQS poniżej progu), więc kolejne wykonania z tym samym wynikiem nie tworzą nowych. Ponawianie nieudanych dostaw webhookiem: rola STEWARD lub ADMIN; kanały dostarczania ustawia ADMIN.”

### 8.9 Użytkownicy (`/users`, bez makiety; `admin`)

Tabela: E-mail, Rola (lista wyboru, zapis przez `PATCH`), Aktywny (przełącznik, `PATCH`), Utworzono, akcja „Zmień hasło” (pole nowego hasła, min. 8 znaków). Panel „Nowy użytkownik”: E-mail, Hasło, Rola, „Dodaj użytkownika”. Komunikaty 409 (zajęty e-mail, ostatni aktywny administrator) wyświetlane bez zmian z API. Styl jak w katalogu reguł.

## 9. Kroki implementacji

Kolejność: F0, F1, F2, F3, F4, B1, B2, F5, F6, F7, F8, F9, F10, F11. Każdy krok kończy się raportem: lista zmienionych plików, wynik poleceń weryfikacyjnych, odstępstwa od specyfikacji z uzasadnieniem, propozycja komunikatu commita.

### F0. Punkt wyjścia

- Gałąź `feature/frontend` utworzona z `feature/model-api`. Dokumenty (`docs/FRONTEND.md`, `docs/mockups/`, `docs/DECISIONS.md`, `CLAUDE.md`) są już w drzewie roboczym; zaproponować komunikat commita dokumentacji.
- Baseline: `docker-compose up -d`; w `backend`: `pytest -v`, `ruff check . && ruff format --check .`; w `frontend`: `npm ci`, `npm run build`, `npm run lint`. Zapisać wersje Node i npm.
- Zero zmian w kodzie. Raport: wyniki baseline, ewentualne błędy do naprawy, pytania.

### F1. Podstawa projektu frontendu

- Usunąć zawartość szablonu (licznik, `App.css`, nieużywane zasoby w `src/assets` i `public`).
- Zależności (po zgodzie użytkownika w prompcie): usunąć `chart.js` i `react-chartjs-2`; dodać `recharts`, `react-router-dom`, `tailwindcss` oraz `@tailwindcss/vite`, w `devDependencies` `vitest`. Przed instalacją sprawdzić zgodność `@tailwindcss/vite` z zainstalowaną wersją Vite; przy niezgodności zatrzymać się i zgłosić (alternatywa `@tailwindcss/postcss`).
- `vite.config.ts`: wtyczki React i Tailwind, konfiguracja Vitest (środowisko `node`). `src/index.css`: `@import "tailwindcss"`, czcionki w `@theme`, `color-scheme: dark`, tło i kolor tekstu z sekcji 7. `index.html`: `lang="pl"`, tytuł „Data Quality Monitor”, link do czcionek Inter i JetBrains Mono. `src/vite-env.d.ts` z `VITE_API_URL`; `frontend/.env.example` z `VITE_API_URL=http://127.0.0.1:8000`; upewnić się, że `frontend/.env*` z wyjątkiem `.env.example` jest ignorowane przez git.
- Skrypty `build`, `lint`, `test` (`vitest run --passWithNoTests`). Tymczasowy `App.tsx` z nagłówkiem na tokenach (dowód działania Tailwind).
- Zaktualizować `CLAUDE.md`: dopisać `react-router-dom`, `@tailwindcss/vite` i `vitest` do listy zatwierdzonych bibliotek oraz uzupełnić wiersz stosu frontendu (polecenia `npm run lint` i `npm test` są już opisane).
- **Akceptacja:** `npm run build`, `npm run lint`, `npm test` przechodzą; strona pod `localhost:5173` ma tło `#09090b` i czcionkę Inter; brak `chart.js` w `package.json` i `package-lock.json`.

### F2. Warstwa API, uwierzytelnianie, powłoka

- `api/client.ts`, `api/types.ts` (wszystkie DTO z sekcji 5, enumeracje jako unie małych liter), `api/auth.ts` (logowanie przez `URLSearchParams`), `lib/errors.ts` z testami (łańcuch, tablica z prefiksem `Value error, `, brak sieci).
- `auth/*`, `LoginPage`, `AppShell` i `Sidebar` (sekcja 8.2) bez listy źródeł, trasy z sekcji 6.2 z komponentami zastępczymi (`PageHeader` i „W budowie”), `ForbiddenPage`, `NotFoundPage`.
- **Akceptacja:** logowanie kontem utworzonym przez `create_admin.py` działa; błędne hasło pokazuje „Nieprawidłowy e-mail lub hasło.”; odświeżenie karty zachowuje sesję, nowa karta wymaga logowania; po wygaśnięciu tokenu następuje powrót do logowania z `next`; `viewer` nie widzi Profilowania i Użytkowników, a wejście na `/users` jako `steward` pokazuje „Brak uprawnień do tej strony.”; w konsoli brak błędów.

### F3. Biblioteka komponentów i formatery

- `lib/format.ts`, `dates.ts`, `plural.ts`, `stats.ts`, `labels.ts` z testami Vitest (m.in. „6 540”, „93,8%”, „−0,40”, „1 reguła / 2 reguły / 5 reguł / 12 reguł / 22 reguły”, `parseApiDate`, odchylenie standardowe próby).
- `components/ui/*` zgodnie z sekcją 7: `StatusBadge` (success, failed, error, brak), `Tag`, `ProgressBar` (z opcjonalną kreską progu i kolorem ostrzegawczym), `SegmentedControl`, `DataTable`, `InlineAlert`, `ConfirmDialog` (dialog dostępny z klawiatury, zamykanie Esc, pułapka fokusu), `Skeleton`, `EmptyState`, `ErrorState`, pola formularza z etykietami.
- Trasa `/dev/ui` z galerią komponentów dostępna tylko w trybie deweloperskim (`import.meta.env.DEV`), niewłączana do buildu produkcyjnego.
- **Akceptacja:** testy przechodzą; galeria odpowiada makietom (kolory, promienie, rozmiary); komponenty nie zawierają tekstów specyficznych dla ekranów.

### F4. Bazy danych i wybór źródła

- `api/connections.ts`, `ConnectionContext` (6.4), lista wyboru źródła w menu bocznym, `ConnectionsPage` (8.4), `useResource`.
- **Akceptacja:** administrator dodaje, edytuje próg i nazwę oraz usuwa źródło; `steward` testuje połączenie; `viewer` nie widzi przycisków akcji ani formularza; błędny URI daje komunikat 422 po polsku; wybór źródła przetrwa odświeżenie karty; stan pusty bez źródeł; wygląd zgodny z `connections.png` (wynik udanego i nieudanego testu).

### B1. Backend: `last_execution` w liście reguł

Zakres w sekcji 4. Kryteria: `pytest -v` i `ruff` bez błędów, nowe testy, zaktualizowane `docs/MODEL_API.md`, schemat OpenAPI zawiera `last_execution`. Frontend nie jest zmieniany.

### B2. Backend: parametr `bucket` w trendzie DQS

Zakres w sekcji 4. Kryteria jak w B1. Frontend nie jest zmieniany.

### F5. Katalog reguł

- `api/rules.ts`, `RulesPage`, `RuleForm` (tworzenie i edycja), przepływ „Uruchom” z odpytywaniem (`usePolling`), parametry adresu, `highlight` i wstępne wypełnienie z profilowania.
- Testy Vitest dla czystych funkcji: budowa ładunku `POST /rules/` z formularza (konwersja procentów na ułamki, domyślny wymiar, puste `interval_minutes` jako `null`).
- **Akceptacja:** wszystkie reguły z makiety `rules.png` są odwzorowane; utworzenie reguły każdego z pięciu typów i własnego SQL kończy się wpisem na liście; błąd 422 jest czytelny; „Uruchom” kończy się zaktualizowanym statusem po przetworzeniu przez worker, a przy wyłączonym workerze po 30 s pojawia się komunikat; edycja i usunięcie działają; `viewer` nie ma akcji.

### F6. Historia wykonań

- `api/dashboard.ts` (wykonania), `ExecutionsPage`, panel szczegółów, `ControlChart`, `stats.ts` w użyciu.
- **Akceptacja:** paginacja i filtry zgodne z `total`; zakres dat obejmuje cały wybrany dzień; panel szczegółów pokazuje średnią i odchylenie zgodne z ręcznym przeliczeniem na 20 poprzednich wykonaniach; przypadki: wykonanie `error`, historia krótsza niż 5, `is_outlier` przy `zscore = null`.

### F7. Dashboard

- `DashboardPage` z kartami z sekcji 8.3, `TrendChart` (Recharts), zakresy 7, 30, 90 dni z parametrem `bucket`.
- **Akceptacja:** każdy element z `dashboard.png` ma odpowiednik w danych z API; kolory ostrzegawcze zależą od progu źródła; wymiar bez wyniku pokazuje „—”; zmiana zakresu wysyła `from` i `bucket`; przy 90 dniach liczba punktów nie przekracza 90; źródło bez wyników pokazuje stan pusty.

### F8. Powiadomienia i odznaka

- `api/notifications.ts`, `useUnreadCount`, `NotificationsPage`, odznaka w menu, karta KPI na dashboardzie korzysta z tego samego licznika.
- **Akceptacja:** potwierdzenie zmniejsza licznik w menu bez przeładowania; filtr „Nieprzeczytane” i `rule_id` działają; linki prowadzą do właściwych ekranów; `viewer` nie widzi przycisku „Potwierdź”.

### F9. Profilowanie

- `api/profiling.ts`, `ProfilingPage` z odpytywaniem, panel rozkładu, link do tworzenia reguły.
- **Akceptacja:** przepływ zlecenia z `profiling_queued.png`; zakończenie wykrywane po wzroście `profiled_at`; limit 60 s z komunikatem; liczby w „Pozostałe N wartości” zgodne z sekcją 8.7; strona niedostępna dla `viewer`.

### F10. Użytkownicy

- `api/users.ts`, `UsersPage` (8.9).
- **Akceptacja:** dodanie użytkownika, zmiana roli i aktywności, zmiana hasła; błędy 409 wyświetlane z API; dostęp tylko dla `admin`.

### F11. Dopracowanie i dokumentacja

- Dostępność: etykiety pól, `scope` w nagłówkach tabel, widoczny fokus, `aria-live` dla przepływów asynchronicznych, `prefers-reduced-motion`, obsługa klawiatury w dialogach i przełącznikach.
- Układ od 1024 px, spójne stany pustych danych i błędów, brak ostrzeżeń w konsoli, `npm run build` bez ostrzeżeń o rozmiarze lub z uzasadnionym podziałem kodu (lazy loading tras).
- Dokumentacja: sekcja frontendu w `README`, sprawdzenie, czy opis struktury `/frontend/src` w `CLAUDE.md` odpowiada stanowi faktycznemu, zrzuty ekranu do pracy w `docs/screenshots/`, uzupełnienie `docs/DECISIONS.md` o odstępstwa od ADR-040.
- **Akceptacja:** przejście wszystkich ekranów dla trzech ról; wygląd zgodny z makietami przy 1440 px; lista otwartych decyzji w sekcji 11 zaktualizowana.

### F12. Dostarczanie powiadomień webhookiem

- `api/channels.ts`, `retryDelivery` w `api/notifications.ts`, typy dostaw i kanałów; sekcja „Dostarczanie” na karcie powiadomienia (`DeliveryList`), panel `ChannelsPanel` z `ChannelForm` na ekranie powiadomień (8.8); funkcje czyste z testami: ładunki żądań kanału (`lib/channels.ts`), etykiety i podsumowanie dostaw (`lib/notifications.ts`, `lib/labels.ts`), liczba kanałów (`pluralPl`), czas ostatniej próby (`formatLastAttempt` w `lib/dates.ts`).
- **Akceptacja:** stan dostawy czytelny bez koloru, dostawa bez prób opisana według statusu („oczekuje na pierwszą próbę”, „bez prób”); nagłówki w kolejności `h1` → `h2`; „Ponów” tylko dla `steward` i `admin` przy dostawie `failed`, po sukcesie fokus na nagłówku „Dostarczanie” karty; po ponowieniu i przy wejściu na ekran z dostawą w kolejce odpytywanie kończy się, gdy nic nie jest w kolejce, a bez dostaw w kolejce nie rusza; 503 z ponowienia wyświetlony w karcie, 409 dodatkowo odświeża listę; po usunięciu kanału fokus na nagłówku panelu; panel kanałów i jego dane tylko dla `admin`; sekret nigdy nie jest pokazywany ani zapisywany poza formularzem; puste pola adresu i sekretu przy edycji nie zmieniają kanału; wiadomość testowa i usuwanie z komunikatami po polsku; układ od 1024 px.

## 10. Sposób pracy z Claude Code

Prompt do wklejenia (podstawić numer kroku):

```
Przeczytaj CLAUDE.md, docs/FRONTEND.md i docs/DECISIONS.md. Zrealizuj krok F{N} z sekcji 9
„Kroki implementacji” w docs/FRONTEND.md. Makiety do porównania są w docs/mockups/.
Najpierw pokaż plan (pliki, funkcje, pytania), po mojej akceptacji implementuj, uruchom
npm run build, npm run lint i npm test (dla kroków B1 i B2: pytest -v oraz ruff) i podaj wyniki.
Nie wychodź poza zakres kroku i nie commituj.
```

Po commicie użytkownik pisze „sprawdź krok F{N}”. Przegląd obejmuje: zgodność z zakresem i kryteriami akceptacji kroku, zgodność z kontraktem API (enumeracje małymi literami, ułamki, czas UTC), reguły z `CLAUDE.md`, uruchomienie budowania, lintera i testów na kopii plików oraz porównanie z makietą.

## 11. Kwestie otwarte

1. **Dane osobowe w wynikach profilowania.** Pola `min_value`, `max_value` i `value_distribution` zawierają surowe wartości z bazy źródłowej (w makiecie np. numery PESEL). Frontend wyświetla je tak, jak zwraca API. Wartości nie są maskowane, a dostęp mają role `steward` i `admin`; uzasadnienie i kierunek rozwoju (maskowanie per kolumna) opisuje ADR-045.
2. **Brak statusu zadania profilowania** (ADR-038): zlecenie bez widocznego błędu workera kończy się wyłącznie limitem czasu po stronie interfejsu.
3. **Token bez odświeżania** (60 minut, ADR-037): po wygaśnięciu użytkownik loguje się ponownie, a niezapisany formularz jest tracony.
4. **Kanał powiadomień poza aplikacją**, ostateczny zestaw ról i publiczny zbiór danych: decyzje zamknęły ADR-043 do ADR-046 (webhook w interfejsie w kroku F12), a lista otwartych decyzji w `docs/DECISIONS.md` jest pusta.
5. **Filtry powiadomień po stronie klienta** (ADR-042): `GET /notifications/` nie przyjmuje `rule_id`, więc filtr reguły i przełącznik „Nieprzeczytane” działają na 100 najnowszych powiadomieniach źródła. Starsze powiadomienia reguły nie są widoczne; pełne rozwiązanie wymaga parametru `rule_id` w API.
6. **Przekroczenia progu na agregatach trendu** (ADR-042): punkt alertu jest wyznaczany z ostatniej migawki i `dqs_min` przedziału, więc pierwszy punkt zakresu nie jest oznaczany, a powtórny spadek po przedziale zakończonym pod progiem nie jest wykrywany. Dokładne oznaczenie wymagałoby zwracania przez API momentów przekroczenia albo wszystkich migawek.
7. **Przedziały trendu w UTC** (ADR-041): doby trendu 30 i 90 dni zaczynają się o północy UTC, czyli o 1:00 lub 2:00 czasu polskiego, a etykiety osi pokazują datę w strefie przeglądarki.
8. **Szerokość tabel przy 1024 do 1440 px** (ADR-042): pomiar przy progu paneli bocznych 1280 px wykazał nadmiar szerokości tabeli względem kontenera: reguły 1366 px +74, 1280 px +160, 1024 px +80 (strona +19 px); historia wykonań 1280 px +62; profilowanie 1280 px +45; dashboard „Wyniki per tabela” 1024 px +32; Bazy danych 1024 px strona +9 px. Po poprawkach panele stoją obok tabeli od 1440 px (reguły, użytkownicy) i od 1366 px (historia, profilowanie), a kolumna „Wymiar” reguł jest ukryta poniżej 1280 px. Poniżej tych progów panel stoi pod tabelą, więc wybór wiersza przez użytkownika przewija go do widoku i przenosi fokus na jego nagłówek (bez animacji przy `prefers-reduced-motion`); otwarcie strony z wyborem w adresie nie przewija. Kryterium: przy 1024, 1280, 1366 i 1440 px na każdym ekranie `document.documentElement.scrollWidth <= clientWidth`, a w katalogu reguł akcje „Edytuj” i „Uruchom” są widoczne bez przewijania tabeli; pomiar powtarza się w przeglądarce dla trzech ról (lista kontrolna w `docs/screenshots/README.md`).
