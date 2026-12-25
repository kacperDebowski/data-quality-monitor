# Testy aplikacji (Faza 4, krok K2)

Dokument zbiera scenariusze testowe aplikacji: przepływ użytkownika i obsługę błędów, wynik oczekiwany i rzeczywisty oraz dowód (test automatyczny albo sprawdzenie ręczne). Na końcu jest lista defektów z priorytetem. Weryfikację webhooka opisuje osobno `evaluation/webhook_scenarios.md` (krok K1).

## 1. Środowisko i wyniki zbiorcze

Stan z 2026-12-25 (po naprawie D1), gałąź `feature/frontend`, Windows 11, PostgreSQL 15 i Redis 7 w Docker Compose, Python 3.13, Node z `frontend/package.json`.

| Polecenie | Wynik |
|---|---|
| `pytest -v` (backend, `TEST_DATABASE_URL` na bazie `*_test`) | 520 zaliczonych, 0 pominiętych, 0 nieudanych (17 min 22 s) |
| `ruff check .` / `ruff format --check .` | bez uwag / 55 plików sformatowanych |
| `npm run build` / `npm run lint` / `npm test` (frontend) | build poprawny / bez uwag / 149 testów w 16 plikach zaliczonych |
| Migracje od pustej bazy (`dqm_migrations_empty_test`) | `alembic upgrade head` od zera tworzy 9 tabel aplikacji i `alembic_version`, wersja `7c2e9a4d1f60 (head)`; `alembic check`: „No new upgrade operations detected” (migracje zgodne z modelami); baza usunięta po sprawdzeniu |

W K2 dopisano 5 testów (stan przed K2: 500):

- `tests/test_flow.py::test_full_flow_on_read_only_source`: przepływ P1 do P9;
- `tests/test_celery_worker.py`: `test_task_records_unreachable_source_as_error`, `test_task_records_statement_timeout_as_error`, `test_task_records_column_dropped_after_rule_creation` (B1 do B3 na poziomie historii wykonań; wcześniej sprawdzał je tylko silnik);
- `tests/test_rules_api.py::test_execution_waits_in_queue_while_the_worker_is_stopped` (B4; wcześniej endpoint `POST /rules/{id}/execute` nie miał testu).

Po K2 liczba testów backendu wzrosła do 516 (kroki K3 do K6). Przy naprawie D1 dopisano 4 testy:

- `tests/test_rules_api.py`: `test_execution_reports_unavailable_queue` (B4b, 503 przy niedostępnym brokerze), `test_manual_execution_is_published_fail_fast`;
- `tests/test_profiling.py`: `test_request_reports_unavailable_queue` (B4b), `test_request_is_published_fail_fast`.

Migracje sprawdza też automatycznie `test_migrations_match_models_and_downgrade_cleanly` (upgrade od `base`, porównanie z modelami, downgrade do `base`).

## 2. Przepływ użytkownika

Test `test_full_flow_on_read_only_source` przechodzi kroki P1 do P9 jednym ciągiem przez API. Źródłem jest konto utworzone jak w `docs/source_readonly_role.sql` (`SELECT` na schemacie, `default_transaction_read_only`, `statement_timeout`), a tabela `dq_source.customers` ma 6 wierszy ze znanymi defektami. Zadania Celery wykonują się natychmiast w miejsce brokera. Konfigurację wykonuje `admin`, pracę `steward`, odczyt `viewer`.

| ID | Scenariusz | Wynik oczekiwany | Wynik rzeczywisty | Dowód |
|---|---|---|---|---|
| P1 | Źródło z kontem `dq_reader` | Połączenie zapisane; odpowiedź API bez hasła (URI zamaskowany) | Zgodny | `test_flow`, `test_create_connection_stores_ciphertext_and_returns_masked_uri` |
| P2 | Test połączenia | `ok: true`, „Połączenie z bazą źródłową działa.” | Zgodny | `test_flow`, `test_connection_test_succeeds_for_reachable_source` |
| P3 | Profilowanie kolumny `email` | 6 wierszy, 1 NULL, 3 wartości różne | Zgodny | `test_flow`, `test_profiling.py` (19 testów) |
| P4 | Reguły: `null_check`, `duplicate`, `regex`, `range`, `foreign_key`, `custom_sql` | Każda utworzona (200), wymiar z typu kontroli | Zgodny | `test_flow`, `test_rules_api.py` |
| P5 | Uruchomienie ręczne | `queued`; wykonanie z `trigger = manual`; liczby anomalii 1, 2, 1, 2, 1 | Zgodny | `test_flow`, `test_strategies_count_known_defects` |
| P6 | Uruchomienie z harmonogramu | Dyspozytor kolejkuje regułę z interwałem jako `scheduled`, przesuwa `next_run_at` | Zgodny | `test_flow`, `test_scheduler.py` (10 testów) |
| P7 | Dashboard | DQS = (5+4+5+4+5+5)/36; 6 reguł ocenionych; 5 `success`, 1 `failed`; 4 wymiary | Zgodny | `test_flow`, `test_dashboard`, `test_dqs_is_weighted_mean_of_latest_results` |
| P8 | Historia wykonań | Log połączenia: 6 wpisów, poprawne wyzwalacze; historia reguły z wynikiem 1/6 | Zgodny | `test_flow`, `test_executions_log_with_filters_and_pagination` |
| P9 | Potwierdzenie powiadomienia | `rule_failed` dla reguły z progiem 0; `viewer` dostaje 403; `steward` potwierdza; lista nieprzeczytanych pusta | Zgodny | `test_flow`, `test_acknowledge_sets_time_once`, `test_viewer_reads_but_cannot_acknowledge` |
| P10 | Ten sam przepływ w interfejsie (ekrany Bazy danych, Profilowanie, Katalog reguł, Dashboard, Historia, Powiadomienia) | Jak P1 do P9, komunikaty po polsku | Do uzupełnienia | ręcznie, `docs/screenshots/README.md` |

## 3. Obsługa błędów

| ID | Scenariusz | Wynik oczekiwany | Wynik rzeczywisty | Dowód |
|---|---|---|---|---|
| B1 | Zatrzymana baza źródłowa | Test połączenia: `ok: false` z polskim komunikatem; tworzenie reguły i profilowanie: 502; wykonanie: wpis `error` z polskim komunikatem, bez wyniku, poza DQS | Zgodny | `test_task_records_unreachable_source_as_error`, `test_connection_test_reports_unreachable_source`, `test_unreachable_source_returns_bad_gateway`, `test_request_for_unreachable_source_returns_bad_gateway` |
| B2 | Przekroczony `statement_timeout` | Zapytanie przerwane przez serwer; wpis `error`: „Błąd bazy źródłowej: zapytanie przekroczyło limit czasu wykonania (statement_timeout) i zostało przerwane (SQLSTATE 57014).”; poza DQS | Zgodny | `test_task_records_statement_timeout_as_error`, `test_statement_timeout_stops_long_query` |
| B3 | Kolumna usunięta po utworzeniu reguły | Silnik sprawdza identyfikatory przed zapytaniem; wpis `error`: „Kolumna email nie istnieje w tabeli dq_source.leads.”; DQS zostaje przy ostatnim ocenionym wyniku | Zgodny | `test_task_records_column_dropped_after_rule_creation`, `test_identifiers_are_checked_before_query` |
| B4 | Wyłączony worker (broker działa) | `POST /rules/{id}/execute` zwraca `queued`; historia pusta, dopóki worker nie przetworzy zadania; po starcie workera wykonanie się pojawia | Zgodny (API) | `test_execution_waits_in_queue_while_the_worker_is_stopped` |
| B4-UI | Wyłączony worker w interfejsie | Po „Uruchom” interfejs nie pokazuje fałszywego wyniku; wynik pojawia się po starcie workera | Do uzupełnienia | ręcznie |
| B4b | Wyłączony broker (Redis zatrzymany) | Polski komunikat o niedostępnej kolejce (jak przy ponowieniu dostawy, 503) | Zgodny po naprawie D1 (przed naprawą: nieobsłużony wyjątek, 500) | `test_execution_reports_unavailable_queue`, `test_request_reports_unavailable_queue`; sprawdzenie z nieosiągalnym brokerem `redis://127.0.0.1:1/0` |
| B5 | `custom_sql` modyfikujące dane | 422 z nazwą pola, zapytanie nie jest wykonywane (DELETE, UPDATE, CTE z DELETE, wiele instrukcji, SELECT INTO; także w `total_sql`); dane źródła bez zmian; sesja READ ONLY jako druga linia obrony | Zgodny | `test_writing_queries_are_rejected_without_running`, `test_custom_sql_cannot_modify_source` |
| B6 | Wygasły token | 401 „Wymagane zalogowanie (brak, nieprawidłowy lub wygasły token).” | Zgodny | `test_requests_without_valid_token_are_rejected[expired]` |
| B6-UI | Wygasły token w interfejsie | Po 60 minutach pierwsze żądanie z 401 czyści token i przekierowuje na `/login?next=<ścieżka>` (`docs/FRONTEND.md`, sekcja 5.1) | Do uzupełnienia | ręcznie |

## 4. Defekty

| ID | Priorytet | Opis | Odtworzenie | Proponowana poprawka |
|---|---|---|---|---|
| D1 | Średni | Przy niedostępnym brokerze `POST /rules/{id}/execute` i `POST /connections/{id}/profiling` nie obsługują błędu kolejkowania. `delay()` rzuca `kombu.exceptions.OperationalError`, API odpowiada 500 bez polskiego komunikatu, a użytkownik nie wie, że zlecenie nie trafiło do kolejki. Ponowienie dostawy (ADR-048) obsługuje ten przypadek poprawnie (503). | Broker ustawiony na nieosiągalny `redis://127.0.0.1:1/0`, oba żądania po około 4,5 s kończą się wyjątkiem `Error 10061 connecting to 127.0.0.1:1`. | **Naprawiony.** Oba endpointy kolejkują przez `publish_from_request` (`celery_worker.py`): publikacja z `FAST_PUBLISH_OPTIONS`, a odmowa brokera kończy się odpowiedzią 503 z komunikatem „Kolejka zadań jest niedostępna. Zlecenie nie zostało przyjęte; spróbuj ponownie za chwilę.” Testy: `test_execution_reports_unavailable_queue`, `test_request_reports_unavailable_queue` oraz publikacja z szybkimi opcjami (`test_manual_execution_is_published_fail_fast`, `test_request_is_published_fail_fast`). Z nieosiągalnym brokerem oba żądania zwracają 503 po około 4 s. Ten czas wynika z Windows, który na odrzucone połączenie z zamkniętym portem potrzebuje około 2 s na próbę, a szybkie opcje robią dwie próby. Pierwotnie poza zakresem K2 (decyzja: tylko opis). |
| D2 | Niski | Dyspozytor harmonogramu przesuwa `next_run_at` i zatwierdza transakcję przed kolejkowaniem (ochrona przed podwójnym uruchomieniem). Gdy broker odrzuci zadanie po zatwierdzeniu, to uruchomienie zostaje pominięte bez śladu w historii, a reguła wykona się dopiero w następnym interwale. | Obserwacja z przeglądu `dispatch_scheduled_rules`, nieodtworzona; wymaga awarii brokera między zapisem a publikacją, a Beat bez brokera i tak nie uruchomi dyspozytora. | Logowanie nieudanego kolejkowania z identyfikatorem reguły albo cofnięcie `next_run_at` dla reguł, których nie udało się zakolejkować. Do decyzji. |

Obserwacja środowiskowa bez defektu: w K1 jeden przebieg `pytest` tuż po starcie kontenerów dał 278 błędów setupu. Testy, które wtedy padły, przechodzą pojedynczo, a kolejne pełne przebiegi są czyste. Przyczyny nie ustalono. Jeśli wróci, zacząć od sprawdzenia gotowości PostgreSQL przed testami.
