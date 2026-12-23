# K1: ręczne sprawdzenie webhooka

Instrukcja sprawdzenia dostaw webhook (ADR-046, ADR-048) z lokalnym odbiornikiem `evaluation/webhook_receiver.py`. Wynik rzeczywisty wpisz w tabeli na końcu.

## Parametry z kodu, które sprawdzamy

| Element | Wartość | Źródło |
|---|---|---|
| Podpis | `X-DQM-Signature: sha256=<hex>`, HMAC-SHA256 surowej treści | `backend/webhooks.py` |
| Nagłówki dodatkowe | `X-DQM-Event` (rodzaj), `X-DQM-Delivery` (id dostawy; brak w wiadomości testowej) | `backend/celery_worker.py` |
| Limit czasu | 5 s na operację gniazda | `TIMEOUT_SECONDS` |
| Próby | 1 + 2 ponowienia po 10 s i 60 s, potem `failed` | `DELIVERY_RETRY_DELAYS_SECONDS` |
| Przejściowe (ponawiane) | 5xx, 408, 429, limit czasu, brak połączenia | `classify_status` |
| Trwałe (`failed` od razu) | 3xx, pozostałe 4xx, TLS, SSRF, kanał nieaktywny | ADR-048 |
| „Ponów” | zeruje `attempts`, status `pending`, 409 gdy dostawa nie jest `failed`, 503 przy niedostępnym brokerze | `routers/notifications.py` |

## Przygotowanie

1. W `.env` ustaw `WEBHOOK_ALLOW_PRIVATE_TARGETS=true`. Zrestartuj **API i workera** (wiadomość testową wysyła API, dostawy wysyła worker). Uruchom też Beat, jeśli reguły mają się wykonywać z harmonogramu. Do tych scenariuszy wystarczy uruchomienie ręczne.
2. Uruchom odbiornik w osobnym terminalu, w katalogu głównym repozytorium (python z `backend/venv` albo systemowy, wystarczy biblioteka standardowa):

   ```
   python evaluation/webhook_receiver.py --port 8099 --status 200
   ```

   Skrypt zapyta o sekret (`getpass`). Wpisz ten sam, który podasz w kanale. Opcje: `--status <kod>`, `--delay <sekundy>`, `--location <adres>` (nagłówek przy 3xx), `--secret` (pomija pytanie, ale sekret trafia do historii powłoki). Zmiana zachowania wymaga zatrzymania (Ctrl+C) i ponownego uruchomienia.
3. Tabela do wywoływania `RULE_FAILED` w bazie źródłowej używanej do testów (jako właściciel bazy, nie `dq_reader`):

   ```sql
   CREATE TABLE public.webhook_probe (id int PRIMARY KEY, val text);
   INSERT INTO public.webhook_probe SELECT g, 'x' FROM generate_series(1, 10) g;
   GRANT SELECT ON public.webhook_probe TO dq_reader;  -- jeśli źródło używa dq_reader
   ```

   Utwórz regułę `null_check` na `webhook_probe.val` z progiem 0 (bez harmonogramu).
   `RULE_FAILED` powstaje tylko przy przejściu z `success` (albo braku historii) na `failed` (ADR-039). Każde kolejne powiadomienie wymaga więc pary uruchomień:

   ```sql
   UPDATE public.webhook_probe SET val = 'x'  WHERE id = 1;  -- uruchom regułę: success
   UPDATE public.webhook_probe SET val = NULL WHERE id = 1;  -- uruchom regułę: failed + powiadomienie
   ```

4. Jako `admin`: Powiadomienia, panel „Kanały dostarczania”, „Dodaj webhook”: adres `http://127.0.0.1:8099/hook`, sekret, rodzaj zdarzeń tylko `rule_failed` (inne rodzaje dałyby dodatkowe dostawy, np. przy odchyleniu statystycznym).
5. Stan dostaw w bazie aplikacji (np. `docker-compose exec postgres psql -U <POSTGRES_USER> -d data_quality_db`):

   ```sql
   SELECT id, notification_id, channel_id, status, attempts, last_attempt_at, delivered_at, error_message
   FROM notification_deliveries ORDER BY id DESC LIMIT 5;
   ```

   Czasy w bazie są w UTC. Odbiornik wypisuje czas lokalny.

Co pokazuje odbiornik przy każdym żądaniu: numer żądania, `delivery=<id>`, `attempt_seen=<n>` (ile żądań z tym id dostawy odebrał od startu), `signature=VALID|INVALID|MISSING`, wszystkie nagłówki, treść JSON i kod, którym odpowiada.

## Scenariusze

### S1. Wiadomość testowa: poprawny podpis
Odbiornik: `--status 200`. W panelu kanału kliknij „Wyślij wiadomość testową”.
Oczekiwane: w odbiorniku `signature=VALID`, `X-DQM-Event: test`, brak `X-DQM-Delivery`, w treści `"test": true`, `"kind": "test"`, `"event_id": null`, `"rule": null`. W UI komunikat „Wiadomość testowa dostarczona: Odbiorca przyjął wiadomość (HTTP 200).” Kontrola negatywna: uruchom odbiornik z innym sekretem i wyślij test ponownie. Odbiornik pokaże `signature=INVALID`, a UI nadal sukces, bo odbiorca odpowiedział 2xx.

### S2. Reguła failed: dostawa sent
Odbiornik: `--status 200`. Wywołaj `failed` (Przygotowanie, punkt 3).
Oczekiwane: jedno żądanie, `X-DQM-Event: rule_failed`, `X-DQM-Delivery` równe `id` dostawy, `signature=VALID`. Treść zawiera `event_id`, `database`, `rule` (id i nazwa), `message` po polsku (bez wartości z tabeli źródłowej) oraz `url` kończący się na `/notifications`. W bazie `sent`, `attempts = 1`, `delivered_at` ustawione. W UI status „Dostarczono” bez przycisku „Ponów”.

### S3. HTTP 500: 3 próby (10 s, 60 s), potem failed
Odbiornik: `--status 500`. Wywołaj `failed`.
Oczekiwane: trzy żądania z tym samym `X-DQM-Delivery` (`attempt_seen` 1, 2, 3), odstępy około 10 s i około 60 s. W bazie w trakcie `pending` z `attempts` 1, potem 2. Na końcu `failed`, `attempts = 3`, `error_message = "Odbiorca zwrócił kod HTTP 500."`. W logu workera dwa wpisy `Retry in 10s` i `Retry in 60s`. Tę dostawę zostaw do S7.

### S4. Odpowiedź po ponad 5 s: ponowienia, potem failed
Odbiornik: `--status 200 --delay 7`. Wywołaj `failed`.
Oczekiwane: trzy żądania jak w S3, każde przerwane po około 5 s (odbiornik może wypisać `sender closed the connection before the response`). Na końcu `failed`, `attempts = 3`, `error_message = "Odbiorca nie odpowiedział w limicie czasu (5 s)."`. W tym scenariuszu łatwo wykonać S9.

### S5. HTTP 404 i 302: failed po 1 próbie
Odbiornik: `--status 404`, potem `--status 302 --location http://example.com/`. Za każdym razem wywołaj `failed`.
Oczekiwane: jedno żądanie na dostawę, `failed`, `attempts = 1`. Komunikaty: „Odbiorca odrzucił wiadomość (HTTP 404).” oraz „Odbiorca zwrócił przekierowanie (HTTP 302); przekierowania nie są obsługiwane.”. Odbiornik nie dostaje żądania na adres z `Location`.

### S6. Kanał wyłączony między ponowieniami: failed
Odbiornik: `--status 500`. Wywołaj `failed`. Po pierwszym żądaniu, w ciągu 10 s, wyłącz kanał w panelu i zapisz zmiany.
Oczekiwane: odbiornik dostaje tylko jedno żądanie. Druga próba kończy dostawę jako `failed`, `attempts = 2`, `error_message = "Kanał jest nieaktywny."`. Po scenariuszu włącz kanał ponownie.

### S7. „Ponów” po naprawie odbiorcy: sent, licznik prób od nowa
Dostawa `failed` z S3. Uruchom odbiornik z `--status 200`. Jako `admin` albo `steward` kliknij „Ponów” przy tej dostawie.
Oczekiwane: status przechodzi przez „W kolejce” (przycisk znika), potem „Dostarczono” (`sent`). W bazie `attempts = 1` (nie 4), `delivered_at` ustawione, `error_message` puste. W odbiorniku jedno żądanie z tym samym `X-DQM-Delivery` co w S3. Dodatkowo: ponowne „Ponów” na dostawie `sent` przez API (`POST /deliveries/{id}/retry` w `/docs`) zwraca 409.

### S8. WEBHOOK_ALLOW_PRIVATE_TARGETS=false i adres 127.0.0.1: failed, brak żądania
Kanał z adresem `127.0.0.1` musi już istnieć: przy `false` API odrzuca go przy zapisie (422 z komunikatem o ochronie przed SSRF, co też warto sprawdzić, próbując dodać drugi kanał). Ustaw `false` w `.env` i zrestartuj API i workera. Odbiornik: `--status 200`. Kliknij „Ponów” przy dowolnej dostawie `failed` (np. z S5) albo wywołaj nowe `failed`.
Oczekiwane: odbiornik nie dostaje żadnego żądania. Dostawa `failed`, `attempts = 1`, `error_message` = komunikat o adresie lokalnym lub prywatnym (ochrona przed SSRF). „Wyślij wiadomość testową” zwraca w UI „Wiadomość testowa nie dotarła: …” z tym samym komunikatem. Po scenariuszu przywróć `true` na czas pozostałych scenariuszy, a na końcu `false`.

### S9. Inna reguła w czasie oczekiwania na ponowienie: wykonuje się od razu
W trakcie S3 (60 s przerwy przed trzecią próbą) uruchom ręcznie inną regułę.
Oczekiwane: wykonanie kończy się w czasie typowym dla tej reguły (kilka sekund), a nie po zakończeniu ponowień. Ponowienie czeka w brokerze z `countdown`, a worker `--pool=solo` nie jest przez nie zablokowany. W S4 worker jest zajęty tylko przez 5 s samej próby, więc wykonanie zlecone w tym czasie może opóźnić się najwyżej o tyle.

### S10. Steward i viewer: brak panelu kanałów; viewer bez „Ponów”
Zaloguj się jako `steward`, potem jako `viewer`, i otwórz Powiadomienia dla tej samej bazy.
Oczekiwane: obie role nie widzą przycisku ani panelu „Kanały dostarczania”, ale widzą listę dostaw przy powiadomieniu. `steward` widzi „Ponów” przy dostawie `failed`, `viewer` go nie widzi. Kontrola API w `/docs` z tokenem danej roli: `GET /connections/{id}/channels` daje 403 dla obu, `POST /deliveries/{id}/retry` daje 403 dla `viewer`.

## Na koniec

Ustaw `WEBHOOK_ALLOW_PRIVATE_TARGETS=false` w `.env`, zrestartuj API i workera. Usuń kanał testowy oraz tabelę `webhook_probe` i regułę, jeśli nie są potrzebne w kolejnych krokach.

## Wyniki

| Scenariusz | Oczekiwany wynik | Wynik rzeczywisty | Zgodny |
|---|---|---|---|
| S1 wiadomość testowa | `VALID`, sukces w UI; inny sekret: `INVALID` | zgodny z oczekiwanym | tak |
| S2 reguła failed | `sent`, `attempts = 1` | zgodny z oczekiwanym | tak |
| S3 HTTP 500 | 3 żądania, odstępy 10 s i 60 s, `failed`, `attempts = 3` | zgodny z oczekiwanym | tak |
| S4 opóźnienie 7 s | 3 próby po 5 s, `failed`, komunikat o limicie czasu | zgodny z oczekiwanym | tak |
| S5 HTTP 404 / 302 | `failed`, `attempts = 1` | zgodny z oczekiwanym | tak |
| S6 kanał wyłączony | 1 żądanie, `failed`, „Kanał jest nieaktywny.” | zgodny z oczekiwanym | tak |
| S7 „Ponów” | `sent`, `attempts = 1` | zgodny z oczekiwanym | tak |
| S8 SSRF przy `false` | brak żądania, `failed`, komunikat SSRF | zgodny z oczekiwanym | tak |
| S9 inna reguła | wykonanie bez czekania na ponowienia | zgodny z oczekiwanym | tak |
| S10 role | brak panelu kanałów; viewer bez „Ponów” | zgodny z oczekiwanym | tak |

Scenariusze przeszedł ręcznie autor 2026-12-23.

Wykryte błędy (scenariusz, objaw, oczekiwanie): brak.
