# Model danych i kontrakt API

Dokument opisuje docelowy model danych i API (ADR-021 do ADR-026). Stan wyjściowy to `backend/models.py`, `backend/schemas.py` i `backend/main.py`. Zmiany schematu bazy wprowadza się wyłącznie migracjami Alembic (ADR-013). Nazwy w kodzie są angielskie, komunikaty błędów i UI polskie (zgodnie z `CLAUDE.md`).

## 1. Model danych

```mermaid
erDiagram
    USER {
        int id PK
        string email UK
        string password_hash
        enum role
        bool is_active
        datetime created_at
    }
    DATABASE_CONNECTION {
        int id PK
        string name
        text connection_uri_encrypted
        float dqs_alert_threshold
        datetime created_at
    }
    VALIDATION_RULE {
        int id PK
        int database_id FK
        string name
        text description
        enum rule_type
        enum check_type
        enum dimension
        string target_table
        string target_column
        json parameters
        text custom_sql
        text total_sql
        float max_anomaly_ratio
        float weight
        int interval_minutes
        bool is_active
        datetime next_run_at
        datetime created_at
    }
    RULE_EXECUTION_HISTORY {
        int id PK
        int rule_id FK
        datetime execution_time
        enum status
        enum trigger
        int anomaly_count
        int rows_scanned
        int duration_ms
        float anomaly_ratio
        float zscore
        bool is_outlier
        text error_message
    }
    PROFILING_RESULT {
        int id PK
        int database_id FK
        string target_table
        string target_column
        datetime profiled_at
        int row_count
        int null_count
        int distinct_count
        string min_value
        string max_value
        json value_distribution
        int duration_ms
    }
    DQS_SNAPSHOT {
        int id PK
        int database_id FK
        datetime computed_at
        float dqs
        json dimension_scores
    }
    NOTIFICATION {
        int id PK
        int database_id FK
        int rule_id FK
        enum kind
        text message
        datetime created_at
        datetime acknowledged_at
    }
    DATABASE_CONNECTION ||--o{ VALIDATION_RULE : "ma"
    VALIDATION_RULE ||--o{ RULE_EXECUTION_HISTORY : "ma"
    DATABASE_CONNECTION ||--o{ PROFILING_RESULT : "ma"
    DATABASE_CONNECTION ||--o{ DQS_SNAPSHOT : "ma"
    DATABASE_CONNECTION ||--o{ NOTIFICATION : "ma"
    VALIDATION_RULE ||--o{ NOTIFICATION : "wywołuje"
```

### 1.1. Zmiany w istniejących tabelach

| Tabela | Zmiana | ADR |
|---|---|---|
| `DatabaseConnection` | `connection_uri` zastąpione przez `connection_uri_encrypted` (Text, szyfrogram Fernet); nowe `dqs_alert_threshold` (Float, nullable, próg alertu DQS) | 017, 008 |
| `ValidationRule` | `check_type` (wymagany dla `BUILT_IN`), `dimension`, `parameters` (JSON), `max_anomaly_ratio` (domyślnie 0), `weight` (domyślnie 1), `interval_minutes` (null = tylko uruchomienie ręczne), `is_active` (domyślnie true), `next_run_at`, opcjonalne `total_sql` | 009, 011, 012, 014, 023 |
| `RuleExecutionHistory` | `result_value` zmienione na `anomaly_count`; nowe: `rows_scanned`, `duration_ms`, `anomaly_ratio`, `trigger`, `zscore`, `is_outlier` | 012, 008 |

### 1.2. Nowe tabele

- `User`: konto użytkownika z rolą (ADR-018, ADR-026).
- `ProfilingResult`: wynik profilowania jednej kolumny (liczba wierszy, NULL, wartości unikatowe, min, max, rozkład wartości jako JSON).
- `DqsSnapshot`: Data Quality Score bazy po każdym przebiegu reguł; `dimension_scores` to JSON z wynikiem per wymiar. Podstawa trendów i alertów.
- `Notification`: zdarzenie powiadomienia (ADR-025).
- `NotificationChannel`: kanał dostarczania powiadomień bazy poza aplikację (ADR-046, ADR-048): `database_id` (usunięcie bazy usuwa kanały), `channel_type` (`WEBHOOK`), `url_encrypted` i `secret_encrypted` (szyfrogramy Fernet jak `connection_uri`), `kinds` (JSON, lista wartości `NotificationKind`), `is_active`, `created_at`.
- `NotificationDelivery`: jedno powiadomienie wysłane jednym kanałem: `notification_id`, `channel_id` (para unikalna; usunięcie powiadomienia lub kanału usuwa dostawę), `status`, `attempts`, `created_at`, `last_attempt_at`, `delivered_at`, `error_message` (po polsku, bez adresu odbiorcy i treści odpowiedzi).

### 1.3. Enumy

- `RuleType`: `BUILT_IN`, `CUSTOM_SQL` (istniejący).
- `CheckType`: `NULL_CHECK`, `DUPLICATE`, `REGEX`, `RANGE`, `FOREIGN_KEY`.
- `QualityDimension`: `COMPLETENESS`, `UNIQUENESS`, `CONSISTENCY`, `FORMAT` (ADR-009).
- `ExecutionStatus`: `SUCCESS`, `FAILED`, `ERROR` (istniejący).
- `ExecutionTrigger`: `MANUAL`, `SCHEDULED`.
- `UserRole`: `ADMIN`, `STEWARD`, `VIEWER` (roboczo, ADR-026).
- `NotificationKind`: `DQS_BELOW_THRESHOLD`, `RULE_FAILED`, `STATISTICAL_OUTLIER`.
- `NotificationChannelType`: `WEBHOOK` (ADR-046).
- `DeliveryStatus`: `PENDING`, `SENT`, `FAILED`.

### 1.4. Parametry reguł (`parameters`, ADR-011)

| `check_type` | Struktura `parameters` |
|---|---|
| `NULL_CHECK` | brak |
| `DUPLICATE` | brak (duplikaty w `target_column`) |
| `REGEX` | `{"pattern": "<wyrażenie>"}` |
| `RANGE` | `{"min": <liczba lub null>, "max": <liczba lub null>}` |
| `FOREIGN_KEY` | `{"ref_table": "<tabela>", "ref_column": "<kolumna>"}` |

Walidacja struktury odbywa się w schematach Pydantic (unia dyskryminowana po `check_type`).

## 2. Obliczanie wyników

- Wynik wykonania: `anomaly_ratio = anomaly_count / rows_scanned`. Mianownik to `COUNT(*)` z `target_table`, a dla `CUSTOM_SQL` może go nadpisać zapytanie `total_sql` (ADR-023).
- Status: `SUCCESS`, gdy `anomaly_ratio <= max_anomaly_ratio`, w przeciwnym razie `FAILED`. Błąd silnika lub połączenia daje `ERROR`.
- Wykonania ze statusem `ERROR` nie wchodzą do Data Quality Score (ADR-022).
- Data Quality Score: dla każdej aktywnej reguły brane jest ostatnie wykonanie niebędące `ERROR`. Wynik wymiaru i wynik ogólny to średnie ważone `Σ(wᵢ · (1 - aᵢ / nᵢ)) / Σwᵢ`, gdzie `wᵢ` to `weight` reguły (ADR-012).
- `DqsSnapshot` jest zapisywany po zakończeniu każdego wykonania reguły danej bazy. Zdarzenie `DQS_BELOW_THRESHOLD` powstaje, gdy `dqs` spada poniżej `dqs_alert_threshold`, a zdarzenie `RULE_FAILED` przy przejściu `SUCCESS` do `FAILED`.
- Detekcja statystyczna: po zapisie wykonania liczony jest `zscore` z `anomaly_ratio` względem poprzednich wykonań tej reguły. `is_outlier` ustawia się po przekroczeniu progu |z| i powstaje zdarzenie `STATISTICAL_OUTLIER`. Propozycja robocza: okno ostatnich 20 wykonań, minimum 5 wykonań, próg |z| > 3 (parametry do potwierdzenia).

## 3. Harmonogram (ADR-014, ADR-024)

Zadanie okresowe Celery Beat uruchamiane co minutę wybiera aktywne reguły z `interval_minutes` ustawionym i `next_run_at <= teraz`, kolejkuje ich wykonanie (`trigger = SCHEDULED`) i ustawia `next_run_at += interval_minutes`. Reguły bez `interval_minutes` uruchamia się tylko ręcznie. APScheduler jest usuwany z procesu API.

## 4. API

Wszystkie endpointy poza `POST /auth/login` wymagają uwierzytelnienia JWT (ADR-018). Role: `ADMIN` zarządza użytkownikami, połączeniami i regułami, `STEWARD` zarządza regułami i potwierdza powiadomienia, `VIEWER` ma dostęp tylko do odczytu (ADR-026).

### 4.1. Istniejące (rozszerzone)

- `GET/POST/DELETE /connections/`: odpowiedzi zawierają URI z zamaskowanym hasłem (nigdy jawne hasło). `GET /connections/` zwraca listę posortowaną po `id`, więc kolejność nie zmienia się po edycji połączenia.
- `GET/POST/DELETE /rules/`: pola z sekcji 1.1.
- `GET /rules/`: każda reguła na liście ma dodatkowo pole `last_execution`, czyli ostatnie wykonanie dowolnego statusu (także `ERROR`) według `execution_time DESC, id DESC`, albo `null`, gdy reguła nie była uruchamiana (ADR-041). Ostatnie wykonania całej strony wyników są pobierane jednym zapytaniem z funkcją okna, więc liczba zapytań nie zależy od liczby reguł. `GET /rules/{id}`, `POST /rules/` i `PATCH /rules/{id}` zwracają regułę bez tego pola.
- `POST /rules/{id}/execute`: zwraca `queued` i `task_id`, wykonanie ma `trigger = MANUAL`.
- `GET /connections/{id}/dqs/trend`: opcjonalny parametr `bucket` (`hour` lub `day`, inna wartość daje 422). Z nim dla każdego przedziału czasu UTC (`date_trunc`) zwracana jest ostatnia migawka (`computed_at DESC, id DESC`) wraz z `dqs_min`, czyli minimalnym DQS w przedziale; `computed_at` pozostaje czasem tej migawki, a filtry `from` i `to` działają przed grupowaniem (ADR-041). Bez `bucket` zwracane są wszystkie migawki jak dotychczas, a `dqs_min` ma wartość `null`.
- `GET /rules/{id}/history`: nowe parametry `limit`, `offset`, `from`, `to`.

### 4.2. Nowe

| Endpoint | Cel |
|---|---|
| `POST /auth/login` | logowanie, zwraca token JWT |
| `GET /auth/me` | dane zalogowanego użytkownika |
| `GET/POST/PATCH /users/` | zarządzanie użytkownikami (ADMIN) |
| `GET/PATCH /connections/{id}` | szczegóły i edycja połączenia (w tym `dqs_alert_threshold`) |
| `POST /connections/{id}/test` | weryfikacja dostępności źródła |
| `GET /connections/{id}/schema` | tabele i kolumny źródła (introspekcja) |
| `GET /rules/{id}`, `PATCH /rules/{id}` | szczegóły i edycja reguły (m.in. `interval_minutes`, `is_active`) |
| `GET /rules/?database_id=&table=&dimension=&is_active=` | filtrowanie reguł |
| `GET /connections/{id}/dashboard` | DQS, wyniki per wymiar, liczniki statusów, rozkład kategorii błędów |
| `GET /connections/{id}/dqs/trend?from=&to=&bucket=` | trend z `DqsSnapshot`, opcjonalnie jeden punkt na godzinę lub dzień |
| `GET /connections/{id}/quality?level=table\|column` | wyniki per tabela lub kolumna |
| `GET /connections/{id}/executions` | logi wykonań (filtr statusu, paginacja) |
| `POST /connections/{id}/profiling` | zlecenie profilowania (tabela, opcjonalnie kolumna), zwraca `queued` i `task_id` |
| `GET /connections/{id}/profiling?table=&column=` | ostatnie wyniki profilowania |
| `GET /notifications/?database_id=&unread=` | lista powiadomień z polem `deliveries` |
| `POST /notifications/{id}/ack` | potwierdzenie powiadomienia |
| `GET/POST /connections/{id}/channels` | lista i tworzenie kanałów webhook bazy (ADMIN) |
| `PATCH/DELETE /channels/{id}` | edycja i usunięcie kanału (ADMIN) |
| `POST /channels/{id}/test` | podpisana wiadomość testowa (ADMIN) |
| `POST /deliveries/{id}/retry` | ponowienie nieudanej dostawy (STEWARD, ADMIN) |

### 4.3. Webhook (ADR-046, ADR-048)

**Kanały.** `POST /connections/{id}/channels` przyjmuje `url` (http lub https, bez danych logowania), `secret` (16 do 256 znaków), `kinds` (co najmniej jeden rodzaj, bez powtórzeń), opcjonalnie `channel_type` (`webhook`) i `is_active` (domyślnie `true`). Odpowiedź zawiera `id`, `database_id`, `channel_type`, `url_label` (sam schemat i host, np. `https://hooks.example.com`), `kinds`, `is_active` i `created_at`; pełny adres i sekret nigdy nie są zwracane. `PATCH /channels/{id}` zmienia `url`, `secret`, `kinds` i `is_active`; pominięty lub pusty `secret` oznacza brak zmiany, a `channel_type` i `database_id` są niezmienne (422). `DELETE` usuwa kanał razem z historią jego dostaw. `POST /channels/{id}/test` wysyła podpisaną wiadomość z `"test": true` i `"kind": "test"`, nie tworzy powiadomienia ani dostawy i zawsze zwraca 200 z polami `channel_id`, `ok`, `message` (po polsku), `status_code` i `duration_ms`, jak test połączenia (ADR-036).

**Dostawy.** Przy zapisie powiadomienia worker tworzy w tej samej transakcji (w punkcie zapisu SAVEPOINT) dostawę `PENDING` dla każdego aktywnego kanału bazy, którego `kinds` obejmuje rodzaj zdarzenia, i po zatwierdzeniu transakcji kolejkuje zadanie `deliver_notification`. `GET /notifications/` zwraca w każdym powiadomieniu listę `deliveries` (`id`, `channel_id`, `channel_label`, `status`, `attempts`, `last_attempt_at`, `error_message`) pobraną jednym dodatkowym zapytaniem dla całej strony. `POST /deliveries/{id}/retry` przyjmuje tylko dostawę `FAILED` (inaczej 409), zeruje `attempts`, ustawia `PENDING` i kolejkuje wysyłkę. Gdy kolejkowanie się nie uda (broker niedostępny), dostawa wraca do `FAILED` z komunikatem o nieudanym kolejkowaniu, a endpoint zwraca 503; kolejne ponowienie jest wtedy możliwe. Endpoint publikuje zadanie z jedną ponowną próbą połączenia z brokerem i bez subskrypcji wyniku (`ignore_result`), więc przy niedostępnym Redisie odpowiada po kilku sekundach zamiast po około minucie. Komunikat 409: „Ponowić można tylko dostawę, która się nie powiodła.”.

**Żądanie.** `POST` z treścią JSON w UTF-8:

```json
{"event_id": 123, "kind": "rule_failed", "test": false,
 "created_at": "2026-12-22T10:15:00Z", "sent_at": "2026-12-22T10:15:02Z",
 "database": {"id": 1, "name": "Hurtownia"}, "rule": {"id": 5, "name": "Brakujące e-maile"},
 "message": "Reguła „Brakujące e-maile” nie przeszła: ...",
 "url": "http://localhost:5173/notifications"}
```

`rule` ma wartość `null` dla `dqs_below_threshold`, a `url` to `APP_BASE_URL` z dopisanym `/notifications`. Treść zawiera wyłącznie metadane i liczby, bez wartości z baz źródłowych. Nagłówki: `Content-Type: application/json; charset=utf-8`, `X-DQM-Signature: sha256=<hex>` (HMAC-SHA256 surowych bajtów treści z sekretem kanału), `X-DQM-Event` (rodzaj zdarzenia), `X-DQM-Delivery` (identyfikator dostawy) i `User-Agent: DataQualityMonitor-Webhook/1.0`. Odbiorca weryfikuje podpis na niezmienionych bajtach treści, a pole `sent_at` pozwala mu odrzucić powtórzone wiadomości.

**Wynik i ponowienia.** Sukcesem jest odpowiedź 2xx (status `SENT`, `delivered_at`). Limit czasu połączenia i odpowiedzi to 5 s. Odpowiedzi 5xx, 408 i 429, przekroczenie limitu czasu i błąd połączenia są ponawiane przez `self.retry` z opóźnieniem 10 s, a potem 60 s, bez blokowania workera (`--pool=solo`); po trzeciej nieudanej próbie status to `FAILED`. Przekierowania 3xx, pozostałe odpowiedzi 4xx, błąd TLS, adres zablokowany przez ochronę SSRF i nieaktywny kanał kończą dostawę od razu statusem `FAILED`.

**Ochrona SSRF.** Dozwolone są schematy `http` i `https`. Nazwa hosta jest rozwiązywana, a każdy otrzymany adres musi być publiczny: odrzucane są adresy pętli zwrotnej, prywatne, link-local, zarezerwowane, nieokreślone, 100.64.0.0/10, multicast, adresy IPv4 zapisane jako IPv6 i prefiksy NAT64 `64:ff9b::/96` oraz `64:ff9b:1::/48` (np. `64:ff9b::a00:5`, `64:ff9b::7f00:1`). Sprawdzenie działa przy tworzeniu i edycji kanału (422) oraz przed każdą wysyłką. Połączenie idzie na sprawdzony adres, a nagłówek `Host` i nazwa serwera TLS pozostają nazwą z adresu, więc zmiana odpowiedzi DNS po sprawdzeniu nie przekieruje żądania. Gdy nazwa ma kilka adresów, wysyłka próbuje kolejno do trzech sprawdzonych. Przekierowania nie są obsługiwane. `WEBHOOK_ALLOW_PRIVATE_TARGETS=true` w `.env` wyłącza blokadę adresów lokalnych i prywatnych na potrzeby środowiska deweloperskiego.

## 5. Walidacja reguły (Pydantic)

- `BUILT_IN` wymaga `check_type` i `target_column` (poza kontrolami, które jej nie potrzebują).
- `CUSTOM_SQL` wymaga `custom_sql`, a `check_type` ma być pusty.
- `parameters` musi odpowiadać strukturze z sekcji 1.4.
- `target_table` i `target_column` muszą istnieć w schemacie źródła (introspekcja, ADR-016).
- `max_anomaly_ratio` w zakresie 0 do 1, `weight` większe od 0, `interval_minutes` większe od 0 lub puste.

## 6. Sugerowana kolejność implementacji

Każdy krok to osobny, testowalny zakres (`pytest`, `ruff`) i osobny commit.

1. Konfiguracja z `.env` (usunięcie danych dostępowych z `database.py` i `celery_worker.py`), `CORSMiddleware`.
2. Alembic: konfiguracja i migracja startowa odpowiadająca obecnemu schematowi.
3. Szyfrowanie Fernet i maskowanie URI (migracja `connection_uri` do `connection_uri_encrypted`).
4. Rozszerzenie modelu o pola reguł i historii (sekcje 1.1 i 1.3), migracja.
5. Silnik reguł: wzorzec Strategy, typy NULL_CHECK, DUPLICATE, REGEX, RANGE, FOREIGN_KEY, `CUSTOM_SQL`; zwracane anomalie i liczba przeskanowanych rekordów, czas trwania; normalizacja URI do `postgresql+pg8000://`.
6. Ochrona zapytań: introspekcja schematu, whitelist identyfikatorów, konto tylko do odczytu, `statement_timeout`; endpoint `GET /connections/{id}/schema`.
7. Obliczanie DQS, `DqsSnapshot`, endpointy dashboardu, trendu, wyników per tabela i kolumna, logów wykonań.
8. Dyspozytor harmonogramu w Celery Beat, usunięcie APScheduler, `PATCH /rules/{id}`.
9. Pozostałe endpointy połączeń i reguł (test połączenia, `GET /{id}`, filtry).
10. Uwierzytelnianie JWT i role (po wyborze biblioteki do JWT).
11. Profilowanie danych (zadanie Celery, `ProfilingResult`, endpointy).
12. Detekcja statystyczna (`zscore`, `is_outlier`) i powiadomienia (`Notification`, endpointy).
13. Webhook: `NotificationChannel`, `NotificationDelivery`, zadanie `deliver_notification`, endpointy kanałów i ponowień (ADR-046, ADR-048).
