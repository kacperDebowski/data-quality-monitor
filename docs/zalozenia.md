\# Założenia pracy inżynierskiej: Data Quality Monitor



\## 1. Cel i zakres systemu

Celem pracy jest zaprojektowanie i implementacja aplikacji webowej do monitorowania jakości danych oraz wykrywania anomalii w relacyjnych bazach danych. System umożliwia podpinanie zewnętrznych źródeł danych, definiowanie reguł walidacyjnych (wbudowanych oraz własnych zapytań SQL), ich asynchroniczne uruchamianie w tle oraz wizualizację wyników i wskaźnika Data Quality Score na dashboardzie analitycznym.



\## 2. Wymagania funkcjonalne

\- Rejestracja i zarządzanie połączeniami do baz danych (przechowywanie URI, weryfikacja dostępności).

\- Katalog reguł walidacyjnych:

&#x20; - wbudowane (`BUILT\_IN`): wykrywanie brakujących wartości (`NULL`), wykrywanie duplikatów (`GROUP BY / HAVING`), walidacja formatu wyrażeniem regularnym (`Regex`),

&#x20; - niestandardowe (`CUSTOM\_SQL`): definiowanie własnych zapytań zliczających anomalie.

\- Asynchroniczne kolejkowanie i wykonywanie zadań walidacyjnych przez workery w tle (bez blokowania głównego wątku API).

\- Rejestrowanie historii wykonań (czas skanowania, liczba przeskanowanych rekordów, liczba wykrytych anomalii, status wykonania, przechwytywanie błędów silnika/połączenia).

\- Dashboard analityczny per baza danych: prezentacja wskaźnika Data Quality Score (kompletność, unikalność, spójność, formaty), rozkładu kategorii błędów oraz logów wykonawczych.



\## 3. Wymagania niefunkcjonalne i architektura

\- Separacja warstwy prezentacji (SPA w React + TypeScript), warstwy API (FastAPI) oraz warstwy przetwarzania asynchronicznego (Celery + Redis).

\- Konteneryzacja usług infrastrukturalnych (PostgreSQL, Redis) przy użyciu Docker Compose.

\- Odporność na awarie baz docelowych (błąd połączenia lub niepoprawne zapytanie SQL rejestrowane jako status błędu zadania bez przerywania pracy workera).



\## 4. Etapy realizacji

\- Faza 1 (Zakończona): Konfiguracja środowiska Docker, schemat bazy danych, modele ORM i podstawowe operacje CRUD.

\- Faza 2 (Zakończona): Integracja brokera Redis i workera Celery, implementacja asynchronicznego silnika walidacji SQL oraz historii wykonań.

\- Faza 3 (W trakcie): Implementacja interfejsu użytkownika w React (Dark Mode, paleta Zinc), podpięcie wykresów (Recharts) oraz integracja z endpointami FastAPI przez Axios.

