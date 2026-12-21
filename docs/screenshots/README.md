# Zrzuty ekranu do pracy

Zrzuty interfejsu wykonane na działającej aplikacji (krok F11 w `docs/FRONTEND.md`). Porównanie z makietami z `docs/mockups/png/`.

## Warunki wykonania

- Okno przeglądarki o szerokości 1440 px (DevTools: tryb urządzenia, Responsive, 1440 × 900), skala 100%.
- Źródło z danymi pokazującymi wszystkie stany: reguły każdego typu, wykonania `success`, `failed` i `error`, odchylenie statystyczne, spadek DQS poniżej progu, nieprzeczytane i potwierdzone powiadomienia, wynik profilowania.
- Zalogowany użytkownik zgodny z nazwą pliku. Format PNG.

## Lista plików

| Plik | Ekran i stan | Makieta |
|---|---|---|
| `login.png` | logowanie z komunikatem błędu | brak |
| `dashboard_steward.png` | dashboard z trendem 30 dni i punktem alertu | `dashboard.png` |
| `connections_admin.png` | bazy danych z formularzem „Nowe połączenie” | `connections.png` |
| `rules_steward.png` | katalog reguł z panelem „Nowa reguła” (wbudowana, REGEX) | `rules.png` |
| `rules_custom_sql_steward.png` | panel „Nowa reguła” w trybie „Własne SQL” | `rules_custom_sql.png` |
| `rules_foreign_key_steward.png` | panel „Nowa reguła” z kluczem obcym | `rules_foreign_key.png` |
| `rules_edit_steward.png` | tryb edycji reguły | brak |
| `rules_viewer.png` | katalog reguł bez akcji i bez panelu | brak |
| `executions_steward.png` | historia wykonań z panelem szczegółów odchylenia | `executions.png` |
| `profiling_steward.png` | profilowanie z panelem rozkładu wartości | `profiling.png` |
| `profiling_queued_steward.png` | profilowanie w kolejce | `profiling_queued.png` |
| `notifications_steward.png` | powiadomienia, filtr „Wszystkie” | `notifications.png` |
| `notifications_unread_steward.png` | powiadomienia, filtr „Nieprzeczytane” | `notifications_unread.png` |
| `users_admin.png` | zarządzanie użytkownikami | brak |
| `forbidden_viewer.png` | `/profiling` otwarte jako `viewer` | brak |

## Lista kontrolna przejścia ekranów

Dla każdej roli (`admin`, `steward`, `viewer`) przy 1440 px, a układ dodatkowo przy 1024 px:

- [ ] Menu boczne pokazuje tylko pozycje dostępne dla roli; odznaka nieprzeczytanych zgadza się z ekranem powiadomień.
- [ ] Dashboard: KPI, wymiary, trend 7, 30 i 90 dni, kategorie błędów, wyniki per tabela i per kolumna, reguły wymagające uwagi, ostatnie wykonania.
- [ ] Bazy danych: test połączenia (`steward`, `admin`), dodanie, edycja i usunięcie (`admin`).
- [ ] Katalog reguł: filtry w adresie, utworzenie reguły każdego typu, błąd 422, „Uruchom” do zmiany statusu, komunikat po 30 s przy wyłączonym workerze, edycja i usunięcie; `viewer` bez akcji.
- [ ] Historia wykonań: filtry, zakres dat obejmujący cały dzień, paginacja zgodna z licznikiem, panel szczegółów (wykonanie `error`, historia krótsza niż 5, odchylenie przy `z-score` równym `null`).
- [ ] Profilowanie: zlecenie, zakończenie po wzroście czasu profilu, komunikat po 60 s, link „Utwórz regułę dla tej kolumny”; `viewer` widzi ekran braku uprawnień.
- [ ] Powiadomienia: filtr „Nieprzeczytane”, filtr reguły z adresu, linki, „Potwierdź” zmniejsza odznakę bez przeładowania; `viewer` bez przycisku.
- [ ] Użytkownicy (`admin`): dodanie, zmiana roli i aktywności, zmiana hasła, błędy 409 z API, zablokowane własne konto.
- [ ] Konsola przeglądarki bez ostrzeżeń i błędów na każdym ekranie.
- [ ] Klawiatura: Tab przechodzi przez wszystkie akcje z widocznym fokusem, Esc zamyka dialog, strzałki zmieniają przełączniki.
- [ ] Tabela reguł przy 1440 px mieści się w karcie bez przewijania poziomego (pomiar z poprawek F5).
