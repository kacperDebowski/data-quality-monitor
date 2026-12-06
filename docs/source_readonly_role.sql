-- Konto tylko do odczytu dla monitorowanej bazy źródłowej (ADR-016).
-- Uruchom jako właściciel bazy lub superużytkownik, np.:
--   psql -h <host> -p <port> -U <admin> -d <baza_zrodlowa> -f source_readonly_role.sql
-- Przed uruchomieniem zmień nazwę bazy, schematy i hasło.

CREATE ROLE dq_reader LOGIN PASSWORD 'zmien-to-haslo';

GRANT CONNECT ON DATABASE source_db TO dq_reader;

-- Powtórz dla każdego monitorowanego schematu.
GRANT USAGE ON SCHEMA public TO dq_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dq_reader;
-- Tabele tworzone później przez bieżącego użytkownika również będą dostępne do odczytu.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO dq_reader;

-- Druga linia obrony obok sesji READ ONLY i statement_timeout ustawianych przez aplikację.
ALTER ROLE dq_reader SET default_transaction_read_only = on;
ALTER ROLE dq_reader SET statement_timeout = '60s';

-- Adres połączenia w aplikacji:
--   postgresql://dq_reader:zmien-to-haslo@<host>:<port>/source_db
-- Introspekcja (GET /connections/{id}/schema) pokaże wyłącznie tabele, do których rola ma uprawnienia.
