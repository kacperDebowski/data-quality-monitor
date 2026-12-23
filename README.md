# Data Quality Monitor

System do ciągłego monitorowania jakości danych i regułowego wykrywania anomalii w bazach PostgreSQL, zrealizowany w ramach pracy inżynierskiej. Użytkownik podpina bazę źródłową i definiuje reguły:
- braki danych (`NULL`);
- duplikaty;
- format (wyrażenie regularne);
- zakres wartości;
- klucz obcy;
- własne zapytanie SQL.

Reguły wykonują się w tle według harmonogramu. Dashboard pokazuje Data Quality Score, wyniki na poziomie tabeli i kolumny, trendy, profilowanie danych, statystyczną detekcję odchyleń i powiadomienia, także webhookiem.

## Stos technologiczny

- Backend: Python 3.13, FastAPI, SQLAlchemy, Alembic, Celery z Celery Beat, Redis 7, sterownik `pg8000`.
- Bezpieczeństwo: szyfrowanie adresów źródeł (Fernet), tokeny JWT, hasła Argon2id, role `admin`, `steward` i `viewer`.
- Frontend: React, TypeScript, Vite, Tailwind CSS 4, React Router, Recharts.
- Baza aplikacji: PostgreSQL 15 w Docker Compose.

## Struktura repozytorium

| Katalog | Zawartość |
|---|---|
| `backend/` | API (`main.py`, `routers/`), silnik reguł (`engine.py`), worker i harmonogram (`celery_worker.py`), migracje (`alembic/`), testy (`tests/`) |
| `frontend/` | Aplikacja React (`src/`) |
| `evaluation/` | Skrypty studium przypadku: zbiór syntetyczny, ewaluacja, import Olist, raporty; wyniki w `evaluation/results/` |
| `docs/` | Model danych i API (`MODEL_API.md`), specyfikacja frontendu (`FRONTEND.md`), dziennik decyzji (`DECISIONS.md`), testy (`TESTS.md`), skrypt konta tylko do odczytu (`source_readonly_role.sql`) |

## Konfiguracja (`.env`)

Plik `.env` w katalogu głównym tworzy się na wzór `.env.example`. Nie trafia do repozytorium ani do obrazów Dockera.

| Zmienna | Znaczenie |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Konto i baza kontenera PostgreSQL (domyślna baza `data_quality_db`) |
| `DATABASE_URL` | Baza aplikacji, lokalnie `postgresql+pg8000://<użytkownik>:<hasło>@127.0.0.1:5433/<baza>` (port 5433, adres IPv4) |
| `REDIS_URL` | Broker Celery, domyślnie `redis://127.0.0.1:6379/0` |
| `FERNET_KEY` | Klucz szyfrowania adresów źródeł: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `JWT_SECRET_KEY` | Klucz podpisu tokenów, co najmniej 32 znaki: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Ważność tokenu, domyślnie 60 |
| `CORS_ORIGINS` | Adresy frontendu oddzielone przecinkami, domyślnie `http://localhost:5173` |
| `APP_BASE_URL` | Adres aplikacji w treści webhooków, domyślnie `http://localhost:5173` |
| `SOURCE_STATEMENT_TIMEOUT_SECONDS` | Limit czasu zapytań do baz źródłowych, domyślnie 30 |
| `WEBHOOK_ALLOW_PRIVATE_TARGETS` | `true` dopuszcza webhooki na adresy lokalne i prywatne; tylko do testów, domyślnie `false` |
| `SOURCE_HOST_MAP` | Mapowanie adresów źródeł w kontenerach (sekcja „Uruchomienie w Dockerze”); lokalnie puste |
| `TEST_DATABASE_URL` | Baza testów; jej nazwa musi kończyć się na `_test` |

Frontend czyta `VITE_API_URL` (domyślnie `http://127.0.0.1:8000`).

## Uruchomienie lokalne (Windows)

Wymagania: Docker Desktop, Python 3.13, Node.js (wersja 26 używana w obrazie Dockera).

1. Zależności backendu (w katalogu `backend/`):

   ```
   python -m venv venv
   venv\Scripts\activate
   python -m pip install -r requirements-dev.txt
   ```

2. Kontenery, migracje i pierwsze konto administratora (w `backend/`; hasło podaje się w terminalu):

   ```
   docker-compose up -d
   alembic upgrade head
   python create_admin.py --email admin@example.com
   ```

3. Start całej aplikacji: `start.cmd` w katalogu głównym uruchamia kontenery, migracje, API, workera, Beat i frontend w osobnych oknach, a potem otwiera `http://localhost:5173`. `stop.cmd` zamyka te okna i zatrzymuje kontenery.

Ręcznie, każdy proces w osobnym terminalu:

| Proces | Katalog | Polecenie |
|---|---|---|
| API | `backend/` | `uvicorn main:app --reload` |
| Worker | `backend/` | `celery -A celery_worker.celery_app worker --loglevel=info --pool=solo` |
| Beat (harmonogram) | `backend/` | `celery -A celery_worker.celery_app beat --loglevel=info` |
| Frontend | `frontend/` | `npm install`, potem `npm run dev` |

Bez Beata reguły da się uruchamiać tylko ręcznie.

Monitorowana baza powinna mieć konto tylko do odczytu, utworzone według `docs/source_readonly_role.sql`. Adres źródła podaje się w aplikacji, np. `postgresql+pg8000://dq_reader:<hasło>@127.0.0.1:5433/<baza>`.

## Uruchomienie w Dockerze

Cała aplikacja w kontenerach (ADR-049). Najpierw zatrzymaj tryb lokalny (`stop.cmd`), bo oba tryby używają portów 8000 i 5173:

```
docker compose -f docker-compose.yml -f docker-compose.app.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.app.yml run --rm api python create_admin.py --email admin@example.com
```

- Usługi:
  - `migrate` wykonuje `alembic upgrade head` i kończy pracę;
  - `api` działa na `http://localhost:8000`;
  - `worker` i `beat` działają w jednej instancji każdy;
  - `frontend` (nginx) działa na `http://localhost:5173`.
- Zatrzymanie: `docker compose -f docker-compose.yml -f docker-compose.app.yml down`. Dane zostają w woluminie `postgres_data`, wspólnym z trybem lokalnym.
- Adresy w kontenerach: baza aplikacji i Redis są dostępne pod nazwami usług `postgres:5432` i `redis:6379`. `DATABASE_URL` jest składany z `POSTGRES_USER`, `POSTGRES_PASSWORD` i `POSTGRES_DB`, więc hasło ze znakami `@ : / %` trzeba zapisać w postaci zakodowanej.
- Źródła zapisane z adresem `127.0.0.1:5433` działają bez zmian: `SOURCE_HOST_MAP` przekierowuje je w kontenerach na `postgres:5432`.
- Inny adres API dla przeglądarki ustawia się przy budowaniu: `VITE_API_URL=http://<host>:8000`.
- Odbiorca webhooka uruchomiony na komputerze hosta jest dostępny z kontenerów pod `http://host.docker.internal:<port>`. Ten adres jest prywatny, więc wymaga `WEBHOOK_ALLOW_PRIVATE_TARGETS=true` (wyłącznie na czas testów).

## Testy i kontrola jakości kodu

| Część | Katalog | Polecenia |
|---|---|---|
| Backend | `backend/` | `pytest -v`; testy z bazą wymagają `TEST_DATABASE_URL`, bez niej są pomijane |
| Backend | `backend/` | `ruff check .` i `ruff format --check .` |
| Frontend | `frontend/` | `npm test`, `npm run lint`, `npm run build` |

Scenariusze testowe i wyniki są w `docs/TESTS.md`, a ręczna weryfikacja webhooka w `evaluation/webhook_scenarios.md`.

## Studium przypadku

Skrypty uruchamia się interpreterem z `backend\venv`, w katalogu głównym. Hasła do baz i kont pobierają przez `getpass`.

### Zbiór syntetyczny

1. Generowanie danych ze stałym ziarnem: `backend\venv\Scripts\python.exe evaluation\generate_synthetic.py`. Powstają `dq_synthetic.sql`, `ground_truth.csv` i `boundary_cases.csv` w `evaluation/output/synthetic/`, poza repozytorium; skrypt odtwarza je identycznie.
2. Utworzenie bazy `dq_synthetic`, konta `dq_reader` i reguł R1 do R7: `evaluation/rules_synthetic.md`.
3. Precision i recall reguł: `evaluation\evaluate.py --connection-id <id>`.
4. Scenariusz detekcji statystycznej: `evaluation\outlier_scenario.py --connection-id <id> --email <konto> --owner <właściciel bazy>`.
5. Wyniki obu skryptów trafiają do `evaluation/results/`.

### Zbiór Olist

1. Pobierz „Brazilian E-Commerce Public Dataset by Olist” z Kaggle: `https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce`. Pobranie wymaga konta. Rozpakuj 9 plików CSV do katalogu poza repozytorium.
2. Import do bazy `dq_olist` (tworzy bazę i nadaje `SELECT` roli `dq_reader`):

   ```
   backend\venv\Scripts\python.exe evaluation\import_olist.py --csv-dir "<katalog z CSV>" --user <POSTGRES_USER> --create-database
   ```

3. Reguły O1 do O9, uzasadnienie progów i wag oraz przygotowanie źródła: `evaluation/rules_olist.md`.
4. Wyniki i czasy skanów: `evaluation\olist_report.py --connection-id <id>`.

## Dokumentacja decyzji

Decyzje architektoniczne (ADR-001 do ADR-050) są zapisane w `docs/DECISIONS.md`, a model danych i kontrakt API w `docs/MODEL_API.md`.

## Dane zewnętrzne: autorstwo i licencja

Studium przypadku wykorzystuje zbiór **Brazilian E-Commerce Public Dataset by Olist**, którego autorem jest Olist. Zbiór jest udostępniony w serwisie Kaggle (`olistbr/brazilian-ecommerce`) na licencji [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)](https://creativecommons.org/licenses/by-nc-sa/4.0/).

- Licencja wymaga podania autorstwa i wyklucza użycie komercyjne.
- Utwory zależne trzeba udostępniać na tej samej licencji.
- Dane nie są częścią repozytorium: każdy pobiera je sam z Kaggle.

## Autor

Kacper Kamil Dębowski. Aplikacja powstała w ramach pracy inżynierskiej.
