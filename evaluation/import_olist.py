"""Import of the Olist public dataset into the dq_olist database (Phase 4, step K5, ADR-043).

Loads the 9 CSV files of olistbr/brazilian-ecommerce (Kaggle) into tables of the public schema
named after the files without the olist_ prefix and the _dataset suffix. Dates are timestamp and
zip code prefixes are text, so leading zeros are kept. Primary keys are declared where the data
is unique; order_reviews uses (review_id, order_id), because review_id repeats in the data, and
geolocation has none. Foreign keys are not declared: finding their violations is the job of the
foreign_key rules. Column names keep the original spelling (product_name_lenght).

Everything runs in one transaction (tables are dropped and created again, so the import can be
repeated), the data goes in with COPY, and the row count of each table is compared with the
number of records in its CSV file. The password of the owner account is read with getpass.
    backend\\venv\\Scripts\\python.exe evaluation\\import_olist.py --csv-dir <dir> --user <owner>
        [--create-database]
"""

import argparse
import csv
import getpass
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

TABLES = {
    "customers": (
        "olist_customers_dataset.csv",
        """customer_id text PRIMARY KEY,
        customer_unique_id text,
        customer_zip_code_prefix text,
        customer_city text,
        customer_state text""",
    ),
    "geolocation": (
        "olist_geolocation_dataset.csv",
        """geolocation_zip_code_prefix text,
        geolocation_lat double precision,
        geolocation_lng double precision,
        geolocation_city text,
        geolocation_state text""",
    ),
    "orders": (
        "olist_orders_dataset.csv",
        """order_id text PRIMARY KEY,
        customer_id text,
        order_status text,
        order_purchase_timestamp timestamp,
        order_approved_at timestamp,
        order_delivered_carrier_date timestamp,
        order_delivered_customer_date timestamp,
        order_estimated_delivery_date timestamp""",
    ),
    "order_items": (
        "olist_order_items_dataset.csv",
        """order_id text,
        order_item_id integer,
        product_id text,
        seller_id text,
        shipping_limit_date timestamp,
        price numeric(10, 2),
        freight_value numeric(10, 2),
        PRIMARY KEY (order_id, order_item_id)""",
    ),
    "order_payments": (
        "olist_order_payments_dataset.csv",
        """order_id text,
        payment_sequential integer,
        payment_type text,
        payment_installments integer,
        payment_value numeric(10, 2),
        PRIMARY KEY (order_id, payment_sequential)""",
    ),
    "order_reviews": (
        "olist_order_reviews_dataset.csv",
        """review_id text,
        order_id text,
        review_score integer,
        review_comment_title text,
        review_comment_message text,
        review_creation_date timestamp,
        review_answer_timestamp timestamp,
        PRIMARY KEY (review_id, order_id)""",
    ),
    "products": (
        "olist_products_dataset.csv",
        """product_id text PRIMARY KEY,
        product_category_name text,
        product_name_lenght integer,
        product_description_lenght integer,
        product_photos_qty integer,
        product_weight_g integer,
        product_length_cm integer,
        product_height_cm integer,
        product_width_cm integer""",
    ),
    "sellers": (
        "olist_sellers_dataset.csv",
        """seller_id text PRIMARY KEY,
        seller_zip_code_prefix text,
        seller_city text,
        seller_state text""",
    ),
    "product_category_name_translation": (
        "product_category_name_translation.csv",
        """product_category_name text PRIMARY KEY,
        product_category_name_english text""",
    ),
}


def count_records(path: Path) -> int:
    # Records, not lines: review comments contain line breaks inside quoted fields.
    with path.open(encoding="utf-8-sig", newline="") as source:
        return sum(1 for _ in csv.reader(source)) - 1


def create_database(url: URL) -> None:
    server = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if exists:
            print(f"Database {url.database} already exists.")
        else:
            # The name comes from the command line of the person running the import.
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
            print(f"Database {url.database} created.")
    server.dispose()


def import_tables(url: URL, csv_dir: Path, reader_role: str) -> list[tuple[str, int, int, float]]:
    engine = create_engine(url)
    raw = engine.raw_connection()
    report = []
    try:
        cursor = raw.cursor()
        cursor.execute(f"DROP TABLE IF EXISTS {', '.join(TABLES)}")
        for table, (file_name, columns) in TABLES.items():
            path = csv_dir / file_name
            started = time.perf_counter()
            cursor.execute(f"CREATE TABLE {table} (\n        {columns}\n)")
            # Binary stream: the BOM of one file sits in the header line, which COPY skips.
            with path.open("rb") as stream:
                cursor.execute(
                    f"COPY {table} FROM STDIN WITH (FORMAT csv, HEADER true)", stream=stream
                )
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            loaded = cursor.fetchone()[0]
            report.append((table, count_records(path), loaded, time.perf_counter() - started))
            print(f"{table}: {loaded} rows")
        if reader_role:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (reader_role,))
            if cursor.fetchone():
                cursor.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{reader_role}"')
                print(f"SELECT granted to {reader_role}.")
            else:
                print(
                    f"Role {reader_role} does not exist; "
                    "create it as in docs/source_readonly_role.sql."
                )
        raw.commit()
        # ANALYZE outside the import transaction gives the planner statistics for the rules.
        raw.autocommit = True
        cursor.execute("ANALYZE")
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()
        engine.dispose()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Imports the Olist CSV files into dq_olist.")
    parser.add_argument("--csv-dir", type=Path, required=True, help="directory with the 9 files")
    parser.add_argument("--user", required=True, help="owner account of the database")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5433)
    parser.add_argument("--database", default="dq_olist")
    parser.add_argument("--create-database", action="store_true")
    parser.add_argument("--reader-role", default="dq_reader", help="role granted SELECT; '' skips")
    args = parser.parse_args()

    missing = [name for name, _ in TABLES.values() if not (args.csv_dir / name).is_file()]
    if missing:
        sys.exit(f"Missing files in {args.csv_dir}: {', '.join(missing)}")

    url = URL.create(
        "postgresql+pg8000",
        username=args.user,
        password=getpass.getpass(f"Password of {args.user}: "),
        host=args.host,
        port=args.port,
        database=args.database,
    )
    if args.create_database:
        create_database(url)
    report = import_tables(url, args.csv_dir, args.reader_role)

    print("\nTable | CSV records | loaded | seconds")
    mismatches = 0
    for table, expected, loaded, seconds in report:
        flag = "" if expected == loaded else "  MISMATCH"
        mismatches += bool(flag)
        print(f"{table} | {expected} | {loaded} | {seconds:.1f}{flag}")
    if mismatches:
        sys.exit(f"{mismatches} table(s) differ from their CSV files.")
    print("All tables match their CSV files.")


if __name__ == "__main__":
    main()
