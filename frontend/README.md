# Data Quality Monitor: frontend

Interfejs systemu monitorowania jakości danych. Aplikacja React (TypeScript, Vite) korzysta z API FastAPI w katalogu `/backend`. Specyfikacja ekranów i kontrakt API są w `docs/FRONTEND.md`, makiety w `docs/mockups/`, a decyzje architektoniczne w ADR-040 do ADR-042 (`docs/DECISIONS.md`).

## Wymagania

- Node.js w wersji obsługiwanej przez Vite 8 (zalecana bieżąca LTS) i npm.
- Działający backend: kontenery PostgreSQL i Redis, API (`uvicorn main:app --reload`), worker Celery (`--pool=solo` na Windows) oraz Celery Beat dla uruchomień zaplanowanych. Polecenia są w `CLAUDE.md` w katalogu głównym.
- Konto użytkownika. Pierwsze konto administratora tworzy `python create_admin.py --email ...` w katalogu `/backend`.

## Szybkie uruchomienie do testów

W katalogu głównym repozytorium (Windows):

- `start.cmd` uruchamia kontenery PostgreSQL i Redis, wykonuje migracje, otwiera cztery okna (API, Worker, Beat, Frontend) i po chwili przeglądarkę z `http://localhost:5173`. Gdy brakuje `frontend/node_modules`, najpierw wykonuje `npm install`.
- `stop.cmd` zamyka te okna razem z ich procesami i zatrzymuje kontenery.

Wymagane są: działający Docker Desktop, plik `.env` w katalogu głównym i środowisko `backend/venv` z zależnościami. Konto administratora zakłada się raz, ręcznie (`create_admin.py`). Okna zostają otwarte, więc logi i błędy każdej usługi są widoczne.

## Uruchomienie

```bash
npm install
npm run dev
```

Serwer deweloperski działa pod adresem `http://localhost:5173`. Adres API ustawia zmienna `VITE_API_URL` (wzór w `.env.example`); bez niej używany jest `http://127.0.0.1:8000`.

| Polecenie | Działanie |
|---|---|
| `npm run dev` | serwer deweloperski z przeładowaniem |
| `npm run build` | sprawdzenie typów (`tsc -b`) i budowa produkcyjna w `dist/` |
| `npm run preview` | podgląd zbudowanej aplikacji |
| `npm run lint` | ESLint (w tym reguły React Hooks) |
| `npm test` | testy jednostkowe Vitest funkcji czystych w `src/**/*.test.ts` |

W trybie deweloperskim pod `/dev/ui` jest galeria komponentów interfejsu; budowa produkcyjna jej nie zawiera.

## Ekrany i role

| Ekran | Trasa | Role |
|---|---|---|
| Dashboard jakości danych | `/dashboard` | wszystkie |
| Bazy danych | `/connections` | wszystkie (dodawanie, edycja i usuwanie: `admin`; test połączenia: `steward`, `admin`) |
| Katalog reguł | `/rules` | wszystkie (tworzenie, edycja, uruchamianie: `steward`, `admin`) |
| Historia wykonań | `/executions` | wszystkie |
| Powiadomienia | `/notifications` | wszystkie (potwierdzanie: `steward`, `admin`) |
| Profilowanie danych | `/profiling` | `steward`, `admin` |
| Użytkownicy | `/users` | `admin` |

Interfejs ukrywa akcje niedostępne dla roli, ale o uprawnieniach decyduje backend. Wszystkie ekrany poza „Bazy danych” i „Użytkownicy” pracują na źródle wybranym w menu bocznym.

## Struktura `src/`

```
api/          typowane funkcje wywołujące endpointy; types.ts to jedyne miejsce definicji DTO
auth/         token JWT w sessionStorage, kontekst logowania, ochrona tras według ról
context/      wybrane źródło danych i wspólny licznik nieprzeczytanych powiadomień
hooks/        useResource (pobieranie z anulowaniem), usePolling (odpytywanie z limitem), useUnreadCount
lib/          konwersje i formaty (procenty, liczby, daty, liczba mnoga), etykiety, logika ekranów; z testami
components/   layout (powłoka, menu, nagłówek), ui (biblioteka komponentów), charts (Recharts)
pages/        ekrany; podkatalogi zawierają ich części (formularze, panele, karty)
```

## Konwencje

- API zwraca enumeracje małymi literami, odsetki jako ułamki od 0 do 1 i czas UTC bez strefy. Wszystkie konwersje (procenty z polskim przecinkiem, czas w strefie przeglądarki, formy liczby mnogiej) są w `src/lib/`; komponenty nie przeliczają jednostek same.
- Błędy API przechodzą przez `normalizeError` i są wyświetlane po polsku. Kod, nazwy i komentarze są po angielsku, interfejs po polsku.
- Filtry, paginacja i wybrane elementy list są w parametrach adresu, więc widok można odświeżyć i udostępnić.
- Stan serwera pobierają hooki `useResource` i `usePolling`, bez bibliotek do zarządzania stanem (ADR-040). Uruchomienie reguły i profilowanie są śledzone odpytywaniem, bo API nie ma endpointu statusu zadania.
- Wygląd: Tailwind CSS 4, jeden ciemny motyw (paleta `zinc`, akcent `sky`), tokeny z `docs/FRONTEND.md` (rozdział 7). Wykresy wyłącznie w Recharts (ADR-006); paski i rozkłady to HTML i CSS.
- Ekrany za logowaniem są ładowane leniwie (`React.lazy`), więc Recharts trafia tylko do fragmentów dashboardu i historii wykonań.
- Testy Vitest obejmują funkcje czyste (formatery, normalizację błędów, statystykę, budowę ładunków żądań, logikę filtrów); komponentów nie testujemy (ADR-040).
