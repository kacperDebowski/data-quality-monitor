# Faza 4: polecenia dla Claude Code

Faza obejmuje weryfikację webhooka, testy aplikacji, studium przypadku i wdrożenie w Docker Compose.

## Jak używać

1. Wklejaj po jednym poleceniu, w kolejności K1 do K7, każde w nowej sesji Claude Code.
2. Zaakceptuj plan, zanim Claude Code zacznie implementację.
3. Po każdym kroku przejrzyj zmiany i zrób commit samodzielnie.
4. Czynności oznaczone "Ty" wykonujesz ręcznie.

## Zasady wspólne (obowiązują w każdym kroku)

- Przeczytaj `CLAUDE.md`, `docs/DECISIONS.md` i ten plik.
- Najpierw pokaż plan (pliki, funkcje, pytania). Implementuj po akceptacji.
- Nie wychodź poza zakres kroku i nie commituj.
- Nie instaluj bibliotek bez zgody. Skrypty w `evaluation/` korzystają z biblioteki standardowej i zależności backendu.
- Nie wypisuj zawartości `.env`. Hasła skrypt pobiera przez `getpass`; wpisuje je użytkownik.
- Skrypty generujące i importujące dane trafiają do `evaluation/` (ten plik stanowi uzgodnienie wymagane przez ADR-019).
- Precision i recall mierzy skrypt poza aplikacją. Model danych i API pozostają bez zmian.
- Na końcu kroku podaj: zmienione pliki, wyniki poleceń weryfikacyjnych, znalezione problemy, propozycję komunikatu commita.

## K1. Webhook

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K1.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj.

1. Uruchom pytest -v (z TEST_DATABASE_URL; podaj liczbę testów pominiętych), ruff check . oraz
   ruff format --check ., a we frontendzie npm run build, npm run lint, npm test.
2. Wykonaj alembic upgrade head.
3. Napisz evaluation/webhook_receiver.py (biblioteka standardowa): wypisuje nagłówki i treść,
   sprawdza X-DQM-Signature (HMAC-SHA256 z sekretem podanym przy starcie), a kod odpowiedzi i
   opóźnienie przyjmuje z argumentów.
4. Przygotuj instrukcję ręcznego sprawdzenia scenariuszy:
   - wiadomość testowa: poprawny podpis
   - reguła failed: dostawa sent
   - HTTP 500: 3 próby (10 s, 60 s), potem failed
   - odpowiedź po ponad 5 s: ponowienia, potem failed
   - HTTP 404 i 302: failed po 1 próbie
   - kanał wyłączony między ponowieniami: failed
   - "Ponów" po naprawie odbiorcy: sent, licznik prób od nowa
   - WEBHOOK_ALLOW_PRIVATE_TARGETS=false i adres 127.0.0.1: failed, brak żądania
   - inna reguła w czasie oczekiwania na ponowienie: wykonuje się od razu
   - steward i viewer: brak panelu kanałów; viewer bez "Ponów"
Wykryte błędy opisz i zaproponuj poprawkę; każdą poprawkę kodu uzupełnij testem.
```

Ty: ustaw `WEBHOOK_ALLOW_PRIVATE_TARGETS=true` w `.env`, przejdź scenariusze, potem przywróć `false`.

## K2. Testy aplikacji

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K2.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj.

1. Uruchom pełne testy, lintery i build. Zapisz liczby testów.
2. Sprawdź migracje od pustej bazy testowej (nazwa kończy się na _test).
3. Utwórz docs/TESTS.md: scenariusze, oczekiwany wynik, wynik rzeczywisty, lista defektów
   z priorytetem. Uwzględnij:
   - przepływ: źródło z kontem dq_reader (docs/source_readonly_role.sql), test połączenia,
     profilowanie, reguła każdego z 5 typów i custom_sql, uruchomienie ręczne i z harmonogramu,
     dashboard, historia, potwierdzenie powiadomienia
   - błędy: zatrzymana baza źródłowa, przekroczony statement_timeout, usunięta kolumna,
     wyłączony worker, custom_sql modyfikujące dane (422), wygasły token
4. Scenariusze możliwe do zautomatyzowania, a nieobjęte testami, dopisz do backend/tests.
```

Ty: przejdź listę z `docs/screenshots/README.md` dla trzech ról oraz sprawdź układ przy 1024, 1280, 1366 i 1440 px.

## K3. Zbiór syntetyczny

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K3.
Najpierw pokaż plan ze schematem i liczbami defektów, po akceptacji implementuj. Nie commituj.

1. evaluation/generate_synthetic.py ze stałym ziarnem losowym. Tabele customers, products,
   orders, order_items w osobnej bazie dq_synthetic. Wynik: SQL z danymi oraz ground_truth.csv
   (tabela, kolumna, klucz wiersza, typ defektu).
2. Defekty wykrywane: NULL w wymaganym polu, powtórzony e-mail, błędny format e-maila, ujemna
   cena, pozycja bez produktu, data wysyłki przed datą zamówienia.
3. Defekty celowo niewykrywane: pusty tekst zamiast NULL, e-mail różniący się wielkością liter,
   cena 10 razy za wysoka, ale w zakresie.
4. Poprawne wartości graniczne: cena równa minimum, e-mail ze znakiem "+".
5. evaluation/rules_synthetic.md: definicje reguł (typ, parametry, próg, waga).
```

Ty: utwórz bazę, załaduj dane, dodaj konto `dq_reader` i źródło, utwórz reguły w aplikacji. Włącz harmonogram i zostaw worker oraz Beat uruchomione, aby trend objął wiele dni.

## K4. Ewaluacja i detekcja statystyczna

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K4.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj.

1. evaluation/evaluate.py: dla każdej reguły pobiera klucze wierszy uznanych za błędne przy użyciu
   warunków z backend/engine.py (bez kopiowania logiki), porównuje z ground_truth.csv i liczy
   TP, FP, FN, precision i recall dla reguły i wymiaru.
2. Liczenie zgodne z silnikiem: DUPLICATE liczy nadmiarowe kopie, a REGEX, RANGE, FOREIGN_KEY
   i DUPLICATE pomijają NULL. Opisz, jak dopasowujesz duplikaty do wzorca.
3. Porównaj liczby anomalii z anomaly_count w historii wykonań i przelicz DQS ze średniej
   ważonej. Rozbieżności zgłoś.
4. evaluation/outlier_scenario.py: kontrolowane zmiany danych w dq_synthetic między wykonaniami:
   co najmniej 10 wykonań z małą zmiennością, skok (oczekiwane is_outlier i powiadomienie),
   poprawa (brak alarmu), stała historia i wzrost (odchylenie, zscore pusty).
5. Zapisz wyniki w evaluation/results/.
```

## K5. Olist

Ty: pobierz `olistbr/brazilian-ecommerce` z Kaggle (wymaga konta) do katalogu poza repozytorium.

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K5.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj. Katalog z plikami CSV: <ŚCIEŻKA>.

1. evaluation/import_olist.py: import 9 plików CSV do bazy dq_olist; daty jako timestamp,
   kody pocztowe jako tekst.
2. Sprawdź w danych, które z kandydatów mają błędy, zanim zaproponujesz reguły:
   order_delivered_customer_date i product_category_name (NULL), order_reviews.review_id
   (DUPLICATE), customer_zip_code_prefix (REGEX), geolocation_city (REGEX), product_weight_g
   (RANGE), order_items.product_id i kategorie produktów (FOREIGN_KEY), status delivered bez
   daty dostawy (custom_sql).
3. evaluation/rules_olist.md: reguły z uzasadnieniem progów i wag.
4. Po uruchomieniu reguł zapisz wyniki i czasy skanów; wskaż zapytania bliskie limitu 30 s.
```

Ty: utwórz reguły w aplikacji i przeprowadź ocenę użyteczności dashboardu z 3 do 5 osobami (najsłabsza tabela, przyczyna, spadek w czasie, potwierdzenie powiadomienia; notuj powodzenie i czas).

## K6. Docker Compose

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K6.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj.

1. backend/Dockerfile (python:3.13-slim) wspólny dla API, workera i Beat.
2. frontend/Dockerfile dwuetapowy (build w Node, nginx) i frontend/nginx.conf z obsługą tras SPA.
3. docker-compose.app.yml obok istniejącego docker-compose.yml, którego używa start.ps1.
   Usługi: migrate (alembic upgrade head, jednorazowo), api (8000), worker (--pool=solo),
   beat (jedna instancja), frontend (5173:80); healthcheck dla postgres i redis.
4. Nadpisz DATABASE_URL i REDIS_URL nazwami usług; VITE_API_URL jako argument budowania.
5. Uzupełnij .dockerignore o **/venv, **/__pycache__, **/dist.
6. Dopisz ADR-049 o adresach i uruchomieniu w kontenerach.
Sprawdź: docker compose -f docker-compose.yml -f docker-compose.app.yml up --build,
utworzenie administratora, regułę ręczną i z harmonogramu, webhook.
```

Ty: w zapisanych źródłach zmień `127.0.0.1:5433` na `postgres:5432`.

## K7. Zamknięcie

```
Przeczytaj CLAUDE.md, docs/DECISIONS.md i docs/FAZA4.md. Zrealizuj krok K7.
Najpierw pokaż plan, po akceptacji implementuj. Nie commituj.

1. README.md: uruchomienie lokalne i w Dockerze, pobranie i import Olist, autorstwo i licencja
   CC BY-NC-SA 4.0.
2. ADR dla metody ewaluacji w docs/DECISIONS.md.
3. docs/zalozenia.md: kanał powiadomień, role, status Fazy 4. Status zakresu zmień tylko po
   potwierdzeniu przez użytkownika.
4. Popraw komentarz przy UserRole w backend/models.py (ADR-044).
5. Uruchom testy, lintery i build na końcowym kodzie.
```

Ty: zrób zrzuty z `docs/screenshots/README.md` na danych ze studium i zsynchronizuj dokumenty projektu.
