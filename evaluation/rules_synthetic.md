# Zbiór syntetyczny `dq_synthetic`: reguły i przygotowanie

Zbiór z wstrzykniętymi defektami o znanej liczbie (ADR-019) służy do pomiaru precision i recall w kroku K4. Dane generuje `evaluation/generate_synthetic.py` (ziarno `20261223`, stała data bazowa 2026-01-01, wynik zawsze identyczny). Wygenerowane pliki leżą w `evaluation/output/synthetic/` i nie są w repozytorium (`.gitignore`), bo skrypt odtwarza je bajt w bajt.

## 1. Zawartość zbioru

| Tabela | Klucz | Wiersze | Kolumny |
|---|---|---|---|
| `customers` | `customer_id` | 2000 | `full_name`, `email`, `city`, `created_at` |
| `products` | `product_id` | 300 | `name`, `category`, `price numeric(10,2)` |
| `orders` | `order_id` | 8000 | `customer_id`, `order_date`, `shipped_date`, `status` |
| `order_items` | `order_item_id` | 20 169 | `order_id`, `product_id`, `quantity`, `unit_price` |

Klucze obce nie są zadeklarowane, żeby dało się zapisać pozycje bez produktu. Każdy wiersz z defektem ma dokładnie jeden defekt, więc liczby dla reguł się nie nakładają. Imiona, nazwiska i miasta zawierają polskie znaki (1016 klientów ma je w `full_name`).

### Defekty (`ground_truth.csv`: `table`, `column`, `row_key`, `defect_type`, `detectable`)

| `defect_type` | Miejsce | Liczba | `detectable` | Reguła |
|---|---|---|---|---|
| `null_required` | `customers.full_name` | 40 | yes | R1 |
| `null_required` | `orders.order_date` | 30 | yes | R2 |
| `duplicate_email` | `customers.email`: 20 wartości ×2 i 5 wartości ×3; w pliku tylko nadmiarowe kopie (wiersze inne niż ten o najniższym `customer_id` w grupie) | 30 | yes | R3 |
| `invalid_email_format` | `customers.email`: kropka zamiast `@`, `@@`, brak domeny, `!` w części lokalnej, spacja, domena bez kropki, przecinek na końcu (po 5) | 35 | yes | R4 |
| `negative_price` | `products.price < 0` | 12 | yes | R5 |
| `orphan_product` | `order_items.product_id` spoza `products` (wartości od 900000) | 50 | yes | R6 |
| `shipped_before_order` | `orders.shipped_date` od 1 do 71 h przed `order_date` | 40 | yes | R7 |
| `empty_string_instead_of_null` | `customers.full_name = ''` | 20 | no | R1 sprawdza tylko `IS NULL` |
| `email_case_variant` | `customers.email`: adres innego klienta zapisany inną wielkością liter (np. `Jan.Kowalski12@EXAMPLE.COM`) | 15 | no | R3 porównuje z rozróżnieniem wielkości liter |
| `price_10x_in_range` | `products.price` 10 razy wyższa od wylosowanej, nadal w zakresie R5 | 10 | no | R5 sprawdza tylko granice |

Razem 237 defektów wykrywanych i 45 celowo niewykrywanych.

### Poprawne wartości graniczne (`boundary_cases.csv`: `table`, `column`, `row_key`, `case`)

| `case` | Miejsce | Liczba | Dlaczego poprawne |
|---|---|---|---|
| `price_equal_to_minimum` | `products.price = 0.01` | 5 | R5 odrzuca tylko `price < min` |
| `email_with_plus` | `customers.email` z `+sklep` w części lokalnej | 15 | `+` jest dozwolony we wzorcu R4 |
| `shipped_at_order_time` | `orders.shipped_date = order_date` | 10 | R7 odrzuca tylko `shipped_date < order_date` |

Wiersz graniczny zgłoszony przez regułę byłby wynikiem fałszywie dodatnim.

## 2. Reguły

Wszystkie reguły dotyczą źródła `dq_synthetic` i schematu `public`. Wymiar wynika z typu kontroli (wartość domyślna). Próg w formularzu podaje się w procentach, a w API jako ułamek.

| ID | Nazwa | Typ | Tabela.kolumna | Parametry | Wymiar | Próg | Waga |
|---|---|---|---|---|---|---|---|
| R1 | Brak imienia i nazwiska klienta | `null_check` | `customers.full_name` | – | kompletność | 1% (`0.01`) | 1 |
| R2 | Brak daty zamówienia | `null_check` | `orders.order_date` | – | kompletność | 0,5% (`0.005`) | 1 |
| R3 | Powtórzony e-mail klienta | `duplicate` | `customers.email` | – | unikalność | 1% (`0.01`) | 1 |
| R4 | Format e-maila klienta | `regex` | `customers.email` | `pattern`: `^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$` | format | 2% (`0.02`) | 1 |
| R5 | Cena produktu w zakresie | `range` | `products.price` | `min`: `0.01`, `max`: `10000` | format | 0% (`0`) | 2 |
| R6 | Pozycja zamówienia bez produktu | `foreign_key` | `order_items.product_id` | `ref_table`: `public.products`, `ref_column`: `product_id` | spójność | 0,1% (`0.001`) | 2 |
| R7 | Wysyłka przed zamówieniem | `custom_sql` | `orders` | `custom_sql`: `SELECT COUNT(*) FROM public.orders WHERE shipped_date < order_date`; `total_sql` puste (mianownik `COUNT(*)` z `orders`) | spójność (wybierz ręcznie) | 1% (`0.01`) | 1 |

Uzasadnienie progów i wag:

- Progi oddają tolerancję biznesową: brak daty zamówienia czy opóźniony zapis wysyłki (R2, R7) w małej skali nie blokuje pracy, a brak danych klienta i duplikaty kont (R1, R3) utrudniają kontakt i raporty. Ujemna cena (R5) jest zawsze błędem, stąd próg 0.
- Waga 2 dla R5 i R6: obie reguły dotyczą danych finansowych (cena, pozycje zamówień), których błędy przenoszą się na przychody i rozliczenia.
- Progi są dobrane tak, żeby dashboard pokazał zarówno reguły spełnione, jak i niespełnione.

### Oczekiwane wyniki (sprawdzone silnikiem na kopii bazy)

| ID | Anomalie | Przeskanowane | Odsetek | Status |
|---|---|---|---|---|
| R1 | 40 | 2000 | 2,000% | `failed` |
| R2 | 30 | 8000 | 0,375% | `success` |
| R3 | 30 | 2000 | 1,500% | `failed` |
| R4 | 35 | 2000 | 1,750% | `success` |
| R5 | 12 | 300 | 4,000% | `failed` |
| R6 | 50 | 20 169 | 0,248% | `failed` |
| R7 | 40 | 8000 | 0,500% | `success` |

Oczekiwany DQS: średnia ważona wyników `1 - odsetek` z wagami 1, 1, 1, 1, 2, 2, 1, czyli około **0,9838** (98,38%). Wymiary: kompletność 0,9881, unikalność 0,9850, format około 0,9675 (R4 waga 1, R5 waga 2), spójność około 0,9967 (R6 waga 2, R7 waga 1).

Pierwsze wykonanie R1, R3, R5 i R6 tworzy powiadomienie `rule_failed`.

## 3. Przygotowanie (wykonuje autor)

Polecenia dla PowerShell w katalogu głównym repozytorium. `<POSTGRES_USER>` to użytkownik kontenera z `.env`.

1. Wygeneruj dane:

   ```
   backend\venv\Scripts\python.exe evaluation\generate_synthetic.py
   ```

2. Utwórz bazę i załaduj dane (plik kopiowany do kontenera, bo przekierowanie `<` nie działa w PowerShell):

   ```
   docker-compose exec postgres psql -U <POSTGRES_USER> -d postgres -c "CREATE DATABASE dq_synthetic"
   docker cp evaluation\output\synthetic\dq_synthetic.sql data-quality-monitor-postgres-1:/tmp/dq_synthetic.sql
   docker-compose exec postgres psql -U <POSTGRES_USER> -d dq_synthetic -v ON_ERROR_STOP=1 -f /tmp/dq_synthetic.sql
   ```

   Skrypt sam usuwa i tworzy tabele, więc ponowne załadowanie przywraca stan wyjściowy (przydatne w K4).

3. Konto tylko do odczytu według `docs/source_readonly_role.sql`: w `psql` połączonym z `dq_synthetic` (`docker-compose exec postgres psql -U <POSTGRES_USER> -d dq_synthetic`):

   ```sql
   CREATE ROLE dq_reader LOGIN PASSWORD '<hasło>';   -- pomiń, jeśli rola już istnieje
   GRANT CONNECT ON DATABASE dq_synthetic TO dq_reader;
   GRANT USAGE ON SCHEMA public TO dq_reader;
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO dq_reader;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO dq_reader;
   ALTER ROLE dq_reader SET default_transaction_read_only = on;
   ALTER ROLE dq_reader SET statement_timeout = '60s';
   ```

   Ponowne załadowanie danych tworzy tabele od nowa. Domyślne uprawnienia obejmują je tylko wtedy, gdy ładuje ten sam użytkownik, który wykonał `ALTER DEFAULT PRIVILEGES`. W razie wątpliwości powtórz `GRANT SELECT ON ALL TABLES`.

4. W aplikacji (jako `admin`): Bazy danych, nowe źródło `Sklep (syntetyczny)` z adresem `postgresql+pg8000://dq_reader:<hasło>@127.0.0.1:5433/dq_synthetic`, potem „Testuj połączenie”.
5. Utwórz reguły R1 do R7 z tabeli w sekcji 2. Dla każdej włącz harmonogram z interwałem 60 min (Celery Beat i worker muszą działać, ADR-035), żeby trend DQS objął wiele dni.
6. Sprawdź po pierwszych wykonaniach, że liczby anomalii zgadzają się z tabelą „Oczekiwane wyniki”.

## 4. Ewaluacja (K4)

Po kilku wykonaniach reguł R1 do R7:

1. Precision i recall oraz zgodność z historią i DQS (bez haseł, korzysta z `.env`; `<id>` to identyfikator źródła `Sklep (syntetyczny)`):

   ```
   backend\venv\Scripts\python.exe evaluation\evaluate.py --connection-id <id>
   ```

   Wynik: `evaluation/results/synthetic_evaluation.json` i `.md`. Rozbieżność „anomaly_count w historii różni się od liczby z silnika teraz” oznacza, że dane źródła zmieniły się od ostatniego wykonania reguły.

2. Scenariusz detekcji statystycznej: w aplikacji utwórz drugie źródło `Sklep: scenariusz odchyleń` z tym samym adresem `dq_synthetic` (osobne połączenie nie zmienia DQS źródła syntetycznego). Przy działających API i workerze:

   ```
   backend\venv\Scripts\python.exe evaluation\outlier_scenario.py --connection-id <id scenariusza> --email <konto steward lub admin> --owner <POSTGRES_USER>
   ```

   Skrypt pyta o hasło właściciela bazy i hasło konta aplikacji, tworzy tabelę `outlier_probe` (z `GRANT SELECT` dla `dq_reader`) i trzy reguły z prefiksem „Scenariusz odchyleń:”. Wykonuje 13 przebiegów na regułę (około 40 wykonań, kilka minut). Ponowne uruchomienie usuwa reguły poprzedniego przebiegu razem z historią. Wynik: `evaluation/results/outlier_scenario.json` i `.md`.
