# Makiety frontendu (wersja 1)

Wzór układu, hierarchii i stylu dla `frontend/`. Specyfikacja implementacji: `docs/FRONTEND.md`.

- `png/`: zrzuty ekranów przy szerokości 1440 px (ciemny motyw, paleta `zinc`).
- `html/`: statyczne zrzuty DOM tych samych ekranów, do odczytu stylów (kolory, odstępy, rozmiary czcionek). Nie są kodem aplikacji i nie należy ich kopiować do `frontend/src`. Czcionki Inter i JetBrains Mono ładowane są z Google Fonts.

| Plik | Ekran |
|---|---|
| `dashboard` | Dashboard jakości danych |
| `connections` | Bazy danych (źródła); karty pokazują wynik udanego i nieudanego testu połączenia |
| `rules` | Katalog reguł z formularzem „Nowa reguła” (wariant wbudowanej kontroli REGEX) |
| `rules_custom_sql` | Formularz reguły w trybie „Własne SQL” |
| `rules_foreign_key` | Formularz reguły z kontrolą FOREIGN_KEY |
| `executions` | Historia wykonań z panelem szczegółów |
| `profiling` | Profilowanie danych |
| `profiling_queued` | Profilowanie: zadanie w kolejce |
| `notifications` | Powiadomienia |
| `notifications_unread` | Powiadomienia: filtr „Nieprzeczytane” |

Zasady:

- Dane w makietach są przykładowe. Kontrakt danych definiuje API (sekcja 5 w `docs/FRONTEND.md`): wartości enumeracji są małymi literami, odsetki są ułamkami 0 do 1, czas jest w UTC bez strefy.
- Makiety nie obejmują logowania, zarządzania użytkownikami, edycji i usuwania reguły ani okien potwierdzenia; opisano je w sekcji 8 `docs/FRONTEND.md`.
- Wartości minimum i maksimum w makiecie profilowania wyglądają jak dane osobowe (numery PESEL). Sposób ich prezentacji jest kwestią otwartą (sekcja 11 `docs/FRONTEND.md`).
