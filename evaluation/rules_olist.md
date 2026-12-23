# Zbiór Olist `dq_olist`: analiza, reguły i przygotowanie

Publiczny zbiór `olistbr/brazilian-ecommerce` z Kaggle (ADR-043): zamówienia brazylijskiego sklepu internetowego z lat 2016–2018. W odróżnieniu od zbioru syntetycznego rozkład błędów nie jest znany z góry. Reguły powstały po sprawdzeniu danych (sekcja 2), a nie z założeń. Pliki CSV leżą poza repozytorium, a do bazy ładuje je `evaluation/import_olist.py`.

## 1. Tabele po imporcie

| Tabela | Plik | Wiersze | Klucz główny |
|---|---|---|---|
| `customers` | `olist_customers_dataset.csv` | 99 441 | `customer_id` |
| `geolocation` | `olist_geolocation_dataset.csv` | 1 000 163 | brak (powtarzające się wiersze) |
| `orders` | `olist_orders_dataset.csv` | 99 441 | `order_id` |
| `order_items` | `olist_order_items_dataset.csv` | 112 650 | (`order_id`, `order_item_id`) |
| `order_payments` | `olist_order_payments_dataset.csv` | 103 886 | (`order_id`, `payment_sequential`) |
| `order_reviews` | `olist_order_reviews_dataset.csv` | 99 224 | (`review_id`, `order_id`), bo `review_id` się powtarza |
| `products` | `olist_products_dataset.csv` | 32 951 | `product_id` |
| `sellers` | `olist_sellers_dataset.csv` | 3 095 | `seller_id` |
| `product_category_name_translation` | `product_category_name_translation.csv` | 71 | `product_category_name` |

Typy:
- daty są typu `timestamp`;
- kody pocztowe są typu `text`, więc zera wiodące zostają;
- ceny i płatności mają typ `numeric(10,2)`, współrzędne `double precision`;
- wymiary, wagi i liczniki są typu `integer` (wszystkie wartości w plikach są całkowite).

Kluczy obcych nie zadeklarowano, bo ich naruszenia wykrywają reguły. Nazwy kolumn zachowują oryginalną pisownię zbioru (`product_name_lenght`). Plik tłumaczeń ma znak BOM w nagłówku; import go pomija.

## 2. Sprawdzenie kandydatów w danych

Analizę wykonano na plikach CSV, a wyniki potwierdził silnik reguł po imporcie.

| Kandydat | Wynik w danych | Wniosek |
|---|---|---|
| `orders.order_delivered_customer_date` (NULL) | 2965 z 99 441 (2,98%). Według statusu: `shipped` 1107, `canceled` 619, `unavailable` 609, `invoiced` 314, `processing` 301, `delivered` 8, `created` 5, `approved` 2 | Prawie wszystkie braki są uzasadnione, bo zamówienie nie zostało (jeszcze) dostarczone. Błędem jest 8 zamówień `delivered` bez daty (O9). |
| `products.product_category_name` (NULL) | 610 z 32 951 (1,85%); te same produkty nie mają też liczby zdjęć ani długości nazwy i opisu | Rzeczywisty defekt kompletności |
| `order_reviews.review_id` (DUPLICATE) | 814 nadmiarowych kopii (789 wartości, maksymalnie 3 kopie); pary (`review_id`, `order_id`) są unikalne | Ta sama recenzja przypisana do kilku zamówień: identyfikator nie jest unikalny |
| `customers.customer_zip_code_prefix` (REGEX) | 0 naruszeń wzorca `^[0-9]{5}$`; wszystkie kody mają 5 cyfr, także u sprzedawców i w `geolocation` | Kandydat bez błędów w pliku. Reguła chroni przed utratą zer wiodących: 24% kodów (23 995) zaczyna się od zera, a import jako liczba zepsułby je. |
| `geolocation.geolocation_city` (REGEX) | 37 z 1 000 163 wierszy (28 wartości) nie pasuje do wzorca O5 | Błędy kodowania i zapisu, a także prawdopodobne fałszywe alarmy; szczegóły pod tabelą |
| `products.product_weight_g` (RANGE) | 2 NULL, 4 produkty o wadze 0 g, maksimum 40 425 g | Waga 0 g jest błędem. NULL należy do kontroli kompletności (zakres go pomija). |
| `order_items.product_id` (FOREIGN_KEY) | 0 pozycji bez produktu | Kandydat bez błędów |
| `products.product_category_name` → tłumaczenia (FOREIGN_KEY) | 13 produktów w 2 kategoriach bez tłumaczenia: `pc_gamer` (3) i `portateis_cozinha_e_preparadores_de_alimentos` (10) | Niekompletny słownik kategorii |
| `custom_sql`: status `delivered` bez daty dostawy | 8 z 96 478 zamówień `delivered` | Rzeczywisty defekt spójności procesu |

Wartości odrzucone przez wzorzec miasta (O5) dzielą się na trzy grupy:

- **Rzeczywiste błędy:**
  - kodowanie: `sa£o paulo`, `maceia³`, `florian&oacute;polis`, `são joão do pau d%26apos%3balho`, `lambari d%26apos%3boeste`;
  - zbędne znaki: `´teresopolis`, `...arraial do cabo`, `* cidade`, ``santa bárbara d`oeste`` (grawis zamiast apostrofu);
  - podwójne spacje: `itapejara d  oeste` (6 wierszy) i podobne;
  - spacja na końcu: `salvador `;
  - dopisany stan i kraj: `rio de janeiro, rio de janeiro, brasil`.
- **Niejednolity zapis dzielnicy:** `bacaxa (saquarema) - distrito`, `vitorinos - alto rio doce`.
- **Prawdopodobne fałszywe alarmy, czyli poprawne nazwy z cyframi:** `4º centenario`, `4o. centenario`, `colônia z-3`, `quilometro 14 do mutum`, `riacho fundo 2` (8 wierszy). Wzorzec ich nie dopuszcza, bo cyfry w nazwie miasta są wyjątkiem, a dopuszczenie ich osłabiłoby wykrywanie błędów kodowania. Ostrzejszy wzorzec bez dzielnicy w nawiasie odrzuca 46 wierszy, w tym poprawne nazwy typu `itabatan (mucuri)`.

Obserwacje spoza listy kandydatów, bez reguł:
- 1359 zamówień ma datę przekazania przewoźnikowi wcześniejszą niż zatwierdzenie;
- 383 pozycje mają zerowy koszt dostawy;
- 9 płatności ma wartość 0.

## 3. Reguły

Źródło `dq_olist`, schemat `public`. Wymiar wynika z typu kontroli, a dla `custom_sql` wybiera się go ręcznie. Próg w formularzu podaje się w procentach, a w API jako ułamek.

| ID | Nazwa | Typ | Tabela.kolumna | Parametry | Wymiar | Próg | Waga |
|---|---|---|---|---|---|---|---|
| O1 | Brak daty dostarczenia | `null_check` | `orders.order_delivered_customer_date` | – | kompletność | 5% (`0.05`) | 1 |
| O2 | Brak kategorii produktu | `null_check` | `products.product_category_name` | – | kompletność | 1% (`0.01`) | 1 |
| O3 | Powtórzony identyfikator recenzji | `duplicate` | `order_reviews.review_id` | – | unikalność | 0% (`0`) | 1 |
| O4 | Format kodu pocztowego klienta | `regex` | `customers.customer_zip_code_prefix` | `pattern`: `^[0-9]{5}$` | format | 0% (`0`) | 2 |
| O5 | Zapis nazwy miasta | `regex` | `geolocation.geolocation_city` | `pattern`: `^[a-zà-öø-ÿ]+([ '-][a-zà-öø-ÿ]+)*( \([a-zà-öø-ÿ]+([ '-][a-zà-öø-ÿ]+)*\))?$` | format | 0,01% (`0.0001`) | 1 |
| O6 | Waga produktu | `range` | `products.product_weight_g` | `min`: `1`, `max`: `50000` | format | 0% (`0`) | 1 |
| O7 | Pozycja zamówienia bez produktu | `foreign_key` | `order_items.product_id` | `ref_table`: `public.products`, `ref_column`: `product_id` | spójność | 0% (`0`) | 2 |
| O8 | Kategoria bez tłumaczenia | `foreign_key` | `products.product_category_name` | `ref_table`: `public.product_category_name_translation`, `ref_column`: `product_category_name` | spójność | 0% (`0`) | 1 |
| O9 | Dostarczone bez daty dostarczenia | `custom_sql` | `orders` | `custom_sql`: `SELECT COUNT(*) FROM public.orders WHERE order_status = 'delivered' AND order_delivered_customer_date IS NULL`; `total_sql`: `SELECT COUNT(*) FROM public.orders WHERE order_status = 'delivered'` | spójność (wybierz ręcznie) | 0% (`0`) | 2 |

Uzasadnienie progów:

- **O1, 5%:** reguła jest ogólnym wskaźnikiem kompletności. Większość braków to zamówienia w toku albo anulowane, a ich udział zależy od chwili wykonania zbioru (2,98%). Próg 5% alarmuje dopiero przy wyraźnym wzroście. Właściwy błąd mierzy O9. Para O1 i O9 pokazuje w pracy różnicę między brakiem wartości a błędem.
- **O2, 1%:** produkt bez kategorii nie trafia do raportów kategorii i nawigacji sklepu. Niewielki udział jest tolerowany przy imporcie z wielu źródeł sprzedawców, ale 1,85% już nie.
- **O3, O6, O7, O8 i O9, 0%:**
  - identyfikator musi być unikalny (O3);
  - waga 0 g uniemożliwia wycenę wysyłki (O6);
  - osierocone pozycje (O7) i kategorie bez tłumaczenia (O8) psują złączenia;
  - zamówienie dostarczone musi mieć datę dostarczenia (O9).

  Każde wystąpienie jest błędem do poprawienia.
- **O4, 0%:** kod jest kluczem łączenia z `geolocation`; reguła ma zostać spełniona i pilnować przyszłych importów.
- **O5, 0,01%:** dane geolokalizacyjne pochodzą z zewnętrznego źródła i zawierają drobny szum zapisu. Próg toleruje pojedyncze przypadki, w tym znane fałszywe alarmy, ale wykryje masowy problem z kodowaniem.

Uzasadnienie wag: waga 2 dla reguł chroniących powiązania danych (O4 kod pocztowy, O7 pozycje zamówień) i kluczowy etap procesu (O9 dostawa); błędy tych reguł przenoszą się na inne tabele i raporty. Pozostałe mają wagę 1.

### Oczekiwane wyniki (silnik na kopii bazy)

Wynik silnika na kopii bazy, `dq_olist_check_test`, 2026-12-23. Czas to `duration_ms` silnika (zapytanie o anomalie i liczba rekordów) przy lokalnym PostgreSQL 15 w Dockerze. Pełny czas wywołania łącznie z połączeniem wyniósł od 0,04 do 0,19 s.

| ID | Anomalie | Rekordy | Odsetek | Status | Czas [ms] |
|---|---|---|---|---|---|
| O1 | 2965 | 99 441 | 2,982% | `success` | 11 |
| O2 | 610 | 32 951 | 1,851% | `failed` | 4 |
| O3 | 814 | 99 224 | 0,820% | `failed` | 80 |
| O4 | 0 | 99 441 | 0% | `success` | 27 |
| O5 | 37 | 1 000 163 | 0,0037% | `success` | 117 |
| O6 | 4 | 32 951 | 0,012% | `failed` | 6 |
| O7 | 0 | 112 650 | 0% | `success` | 21 |
| O8 | 13 | 32 951 | 0,039% | `failed` | 6 |
| O9 | 8 | 96 478 | 0,0083% | `failed` | 12 |

Oczekiwany DQS: około **0,9952** (99,52%). Wymiary: kompletność 0,9758, unikalność 0,9918, format 0,99996, spójność 0,99989.

Żadne zapytanie nie zbliża się do limitu `statement_timeout` (30 s). Najdłużej trwa O5 na milionie wierszy, około 0,1 s. Ostateczne czasy w aplikacji zapisuje `olist_report.py` (sekcja 4, krok 5).

## 4. Przygotowanie (wykonuje autor)

Polecenia dla PowerShell w katalogu głównym repozytorium. `<POSTGRES_USER>` to użytkownik kontenera z `.env`.

1. Konto `dq_reader` musi istnieć przed importem, żeby import nadał mu `SELECT`. Jeśli powstało w K3, nic nie rób; w przeciwnym razie utwórz je według `docs/source_readonly_role.sql`.
2. Import (skrypt pyta o hasło właściciela; `--create-database` tworzy bazę, jeśli jej nie ma):

   ```
   backend\venv\Scripts\python.exe evaluation\import_olist.py --csv-dir "C:\Users\Kacper\Downloads\zbiór olist" --user <POSTGRES_USER> --create-database
   ```

   Skrypt porównuje liczbę wierszy każdej tabeli z plikiem CSV i nadaje `SELECT` roli `dq_reader`. Ponowne uruchomienie usuwa i tworzy tabele od nowa.

3. Uprawnienia `dq_reader` w nowej bazie (w `psql` połączonym z `dq_olist`):

   ```sql
   GRANT CONNECT ON DATABASE dq_olist TO dq_reader;
   GRANT USAGE ON SCHEMA public TO dq_reader;
   ```

4. W aplikacji (jako `admin`): nowe źródło `Olist` z adresem `postgresql+pg8000://dq_reader:<hasło>@127.0.0.1:5433/dq_olist`, potem „Testuj połączenie” i utworzenie reguł O1 do O9 z sekcji 3. Dla trendu DQS włącz harmonogram (np. 60 min).
5. Po wykonaniu reguł zapisz wyniki i czasy skanów:

   ```
   backend\venv\Scripts\python.exe evaluation\olist_report.py --connection-id <id źródła Olist>
   ```

   Wynik: `evaluation/results/olist_results.json` i `.md`; zapytania, których najdłuższy skan osiągnął 50% limitu `statement_timeout`, są oznaczone jako bliskie limitu.
