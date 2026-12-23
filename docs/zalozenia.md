# Założenia pracy inżynierskiej: Data Quality Monitor

## 1. Cel i zakres systemu

Celem pracy jest zaprojektowanie i implementacja aplikacji webowej do monitorowania jakości danych oraz wykrywania anomalii w relacyjnych bazach danych. System umożliwia podpinanie zewnętrznych źródeł danych (PostgreSQL), definiowanie reguł walidacyjnych (wbudowanych oraz własnych zapytań SQL), ich asynchroniczne uruchamianie w tle, także według harmonogramu, oraz wizualizację wyników, trendów jakościowych i wskaźnika Data Quality Score na dashboardzie analitycznym.

Zakres obowiązkowy (ADR-008): wyniki na poziomie tabeli i kolumny, trendy jakości w czasie, harmonogramowanie sprawdzeń per reguła, moduł profilowania danych, powiadomienia dla stewardów danych, role użytkowników oraz statystyczna detekcja anomalii na historii wyników. Zakres ma status tymczasowy i podlega weryfikacji po oszacowaniu pracochłonności.

## 2. Wymagania funkcjonalne

### 2.1. Źródła danych

- Rejestracja i zarządzanie połączeniami do baz danych PostgreSQL oraz weryfikacja dostępności połączenia.
- Przechowywanie `connection_uri` w postaci zaszyfrowanej algorytmem Fernet; odpowiedzi API zawierają URI z zamaskowanym hasłem (ADR-017).
- Introspekcja schematu źródła (tabele i kolumny), z której korzysta formularz reguł i względem której weryfikowane są identyfikatory użyte w zapytaniach (ADR-016).

### 2.2. Katalog reguł walidacyjnych

- Reguła jest przypisana na stałe do jednej bazy, tabeli i kolumny (ADR-010).
- Reguły wbudowane (`BUILT_IN`): wykrywanie brakujących wartości (`NULL`), duplikatów (`GROUP BY / HAVING`), niezgodności formatu z wyrażeniem regularnym (`Regex`), wartości spoza dopuszczalnego zakresu oraz naruszeń klucza obcego. Parametry specyficzne dla typu kontroli są przechowywane w polu JSON (ADR-011).
- Reguły niestandardowe (`CUSTOM_SQL`): własne zapytania zliczające anomalie, wykonywane z ograniczeniami z ADR-016.
- Każda reguła ma przypisany wymiar jakości, próg akceptowalnego odsetka anomalii i wagę (ADR-009, ADR-012) oraz interwał uruchamiania i flagę aktywności (ADR-014).
- Wymiary jakości: kompletność, unikalność, spójność, formaty (ADR-009).

### 2.3. Wykonywanie reguł i historia

- Asynchroniczne kolejkowanie i wykonywanie zadań walidacyjnych przez workery w tle (bez blokowania głównego wątku API).
- Harmonogramowanie automatycznych sprawdzeń przez Celery Beat z interwałem per reguła (ADR-014).
- Rejestrowanie historii wykonań: moment wykonania, czas trwania skanu, liczba przeskanowanych rekordów, liczba wykrytych anomalii, status wykonania (`SUCCESS`, `FAILED`, `ERROR`) oraz komunikat błędu silnika lub połączenia.

### 2.4. Wskaźnik Data Quality Score

- Wynik reguły wynosi `1 - a / n`, gdzie `a` jest liczbą anomalii, a `n` liczbą przeskanowanych rekordów. Domyślnym mianownikiem jest `COUNT(*)` z tabeli docelowej.
- Reguła kończy się statusem `SUCCESS`, gdy odsetek anomalii nie przekracza progu zdefiniowanego dla reguły.
- Data Quality Score jest średnią ważoną wyników reguł: `DQS = Σ(wᵢ · (1 - aᵢ / nᵢ)) / Σwᵢ`, gdzie `wᵢ` jest wagą reguły (ADR-012).

### 2.5. Dashboard i analityka

- Dashboard per baza danych: Data Quality Score ogółem i w podziale na wymiary, rozkład kategorii błędów oraz logi wykonawcze.
- Prezentacja wyników na poziomie tabeli i kolumny oraz trendów jakości w czasie.
- Moduł profilowania danych: rozkłady wartości, liczba unikatów i odsetek wartości pustych jako kontekst dla wyników walidacji.
- Statystyczna detekcja anomalii na historii wyników reguł.
- Powiadomienia dla stewardów danych o pogorszeniu wskaźników jakości: zdarzenia zapisywane w bazie i widoczne w aplikacji (ADR-025, ADR-039) oraz dostarczanie poza aplikację webhookiem z podpisem HMAC-SHA256, ponowieniami i ochroną przed SSRF (ADR-046, ADR-048). Powiadomienia e-mail pozostają rozszerzeniem opisanym w pracy.

### 2.6. Użytkownicy

- Uwierzytelnianie tokenami JWT i autoryzacja według ról użytkowników (ADR-018). Zestaw ról jest ostateczny (ADR-044):
  - `ADMIN`: użytkownicy, połączenia, kanały powiadomień oraz wszystkie uprawnienia stewarda;
  - `STEWARD`: reguły, ich uruchamianie, profilowanie, potwierdzanie powiadomień i ponawianie dostaw;
  - `VIEWER`: odczyt wyników.

  Szczegółowe uprawnienia opisują ADR-037 do ADR-039.

## 3. Wymagania niefunkcjonalne i architektura

- Separacja warstwy prezentacji (SPA w React + TypeScript, Tailwind CSS, Recharts), warstwy API (FastAPI) oraz warstwy przetwarzania asynchronicznego (Celery + Redis, Celery Beat).
- Konteneryzacja przy użyciu Docker Compose: usługi infrastrukturalne (PostgreSQL, Redis) w trybie deweloperskim oraz cała aplikacja (migracje, API, worker, Celery Beat, frontend) w trybie kontenerowym (ADR-049).
- Wersjonowanie schematu bazy aplikacji migracjami Alembic (ADR-013).
- Odporność na awarie baz docelowych (błąd połączenia lub niepoprawne zapytanie SQL rejestrowane jako status błędu zadania bez przerywania pracy workera).
- Bezpieczeństwo zapytań do baz źródłowych: weryfikacja identyfikatorów względem introspekcji schematu, konto tylko do odczytu, limit czasu zapytania (`statement_timeout`) (ADR-016).
- Rozszerzalność silnika reguł zgodnie ze wzorcem Strategy (osobna klasa dla każdego typu kontroli); obsługa wyłącznie baz PostgreSQL (ADR-015).

## 4. Etapy realizacji

- Faza 1 (Zakończona): Konfiguracja środowiska Docker, schemat bazy danych, modele ORM i podstawowe operacje CRUD.
- Faza 2 (Zakończona): Integracja brokera Redis i workera Celery, implementacja asynchronicznego silnika walidacji SQL oraz historii wykonań.
- Faza 3 (Zakończona): Backend według `docs/MODEL_API.md` (migracje Alembic, szyfrowanie Fernet, silnik reguł Strategy, ochrona zapytań do źródeł, DQS i migawki, harmonogram Celery Beat, JWT i role, profilowanie, detekcja statystyczna i powiadomienia) oraz interfejs React według `docs/FRONTEND.md` (kroki F0 do F11).
- Faza 4 (W trakcie):
  - Zrealizowano:
    - dostarczanie powiadomień webhookiem i jego ręczną weryfikację (ADR-046, ADR-048);
    - testy całej aplikacji (`docs/TESTS.md`);
    - zbiór syntetyczny z ground truth i skrypty ewaluacji (ADR-019, ADR-050);
    - import i analizę zbioru Olist z regułami (ADR-043);
    - wdrożenie w Docker Compose (ADR-049).
  - Pozostało:
    - wyniki ewaluacji i scenariusza detekcji statystycznej na zbiorze syntetycznym oraz wyniki i czasy skanów na zbiorze Olist w `evaluation/results/`;
    - test użyteczności dashboardu z 3 do 5 osobami;
    - zrzuty ekranu do pracy (`docs/screenshots/README.md`).

## 5. Dokumentacja decyzji

Decyzje architektoniczne są zapisane w `docs/DECISIONS.md` (ADR-001 do ADR-050).
