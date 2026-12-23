"""Synthetic shop database with injected defects of known count (Phase 4, step K3, ADR-019).

Writes three files to --out:
- dq_synthetic.sql: tables customers, products, orders and order_items with data, for psql;
- ground_truth.csv: every injected defect (table, column, row_key, defect_type, detectable);
- boundary_cases.csv: correct rows at the edge of a rule, which must not be reported.

Every defective row carries exactly one defect, so the counts per rule do not overlap. Rows that
are deliberately not detectable (detectable = no) show the limits of the rules: an empty string
is not NULL, the duplicate check is case-sensitive and a range does not catch a plausible but
wrong price. The output is deterministic: a fixed seed and a fixed base date, no current time.
Foreign keys are not declared, so order items without a product can be stored; finding them is
the job of the foreign_key rule. Standard library only.
"""

import argparse
import csv
import random
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 20261223
BASE_DATE = datetime(2026, 1, 1)
DEFAULT_OUT = Path(__file__).resolve().parent / "output" / "synthetic"
INSERT_BATCH = 500

CUSTOMER_COUNT = 2000
PRODUCT_COUNT = 300
ORDER_COUNT = 8000
MISSING_PRODUCT_BASE = 900_000

# Injected defects; the names match defect_type in ground_truth.csv.
NULL_FULL_NAME = 40
EMPTY_FULL_NAME = 20
DUPLICATE_GROUPS = ((20, 2), (5, 3))  # 20 values twice and 5 values three times: 30 extra copies
INVALID_EMAIL = 35
EMAIL_CASE_VARIANT = 15
NEGATIVE_PRICE = 12
PRICE_10X = 10
NULL_ORDER_DATE = 30
SHIPPED_BEFORE_ORDER = 40
ORPHAN_PRODUCT = 50

# Correct values at the edge of a rule (boundary_cases.csv).
PRICE_AT_MINIMUM = 5
EMAIL_WITH_PLUS = 15
SHIPPED_SAME_DAY = 10

PRICE_MIN = Decimal("0.01")
FIRST_NAMES = [
    "Anna", "Maria", "Katarzyna", "Małgorzata", "Agnieszka", "Barbara", "Ewa", "Zofia", "Joanna",
    "Magdalena", "Łucja", "Żaneta", "Piotr", "Krzysztof", "Andrzej", "Tomasz", "Paweł", "Michał",
    "Marcin", "Jakub", "Łukasz", "Grzegorz", "Józef", "Stanisław", "Wojciech", "Mateusz",
    "Kacper", "Szymon", "Bartłomiej", "Jędrzej",
]  # fmt: skip
LAST_NAMES = [
    "Nowak", "Kowalski", "Wiśniewski", "Wójcik", "Kowalczyk", "Kamiński", "Lewandowski",
    "Zieliński", "Szymański", "Woźniak", "Dąbrowski", "Kozłowski", "Jankowski", "Mazur",
    "Kwiatkowski", "Krawczyk", "Piotrowski", "Grabowski", "Nowakowski", "Pawłowski", "Michalski",
    "Król", "Wieczorek", "Jabłoński", "Wróbel", "Majewski", "Olszewski", "Stępień", "Górski",
    "Rutkowski", "Sikora", "Baran", "Duda", "Szewczyk", "Tomaszewski", "Pietrzak", "Marciniak",
    "Wróblewski", "Zalewski", "Jakubowski",
]  # fmt: skip
CITIES = [
    "Warszawa", "Kraków", "Łódź", "Wrocław", "Poznań", "Gdańsk", "Szczecin", "Bydgoszcz",
    "Lublin", "Białystok", "Katowice", "Gdynia", "Częstochowa", "Radom", "Toruń", "Kielce",
    "Rzeszów", "Gliwice", "Zabrze", "Olsztyn",
]  # fmt: skip
DOMAINS = ["example.com", "poczta.example.pl", "mail.example.org", "sklep.example.net"]
CATEGORIES = ["Książki", "Elektronika", "Dom i ogród", "Zabawki", "Sport", "Odzież", "Zdrowie"]
PRODUCT_NOUNS = ["Lampa", "Kubek", "Plecak", "Czajnik", "Słuchawki", "Gra", "Koszulka", "Piłka"]
PRODUCT_ADJECTIVES = ["zielony", "duży", "klasyczny", "składany", "wodoodporny", "żółty", "mały"]
STATUSES_SHIPPED = ["shipped", "delivered", "delivered", "delivered"]

TRANSLITERATION = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


def transliterate(value: str) -> str:
    return value.translate(TRANSLITERATION).lower()


def sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return f"'{value:%Y-%m-%d %H:%M:%S}'"
    return "'" + str(value).replace("'", "''") + "'"


class Picker:
    """Draws disjoint row keys, so a row never receives two defects."""

    def __init__(self, rng: random.Random, keys: range):
        self.rng = rng
        self.free = list(keys)
        rng.shuffle(self.free)

    def take(self, count: int) -> list[int]:
        taken, self.free = self.free[:count], self.free[count:]
        return sorted(taken)


class Dataset:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.tables: dict[str, tuple[list[str], list[tuple]]] = {}
        self.defects: list[tuple[str, str, int, str, str]] = []
        self.boundaries: list[tuple[str, str, int, str]] = []

    def defect(self, table: str, column: str, keys, defect_type: str, detectable: bool) -> None:
        for key in keys:
            self.defects.append((table, column, key, defect_type, "yes" if detectable else "no"))

    def boundary(self, table: str, column: str, keys, case: str) -> None:
        for key in keys:
            self.boundaries.append((table, column, key, case))

    def random_time(self) -> datetime:
        return BASE_DATE + timedelta(minutes=self.rng.randrange(360 * 24 * 60))

    def build(self) -> None:
        self.build_customers()
        prices = self.build_products()
        self.build_orders_and_items(prices)

    def build_customers(self) -> None:
        rng = self.rng
        rows = {}
        for customer_id in range(1, CUSTOMER_COUNT + 1):
            first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
            # The id in the local part keeps clean addresses unique.
            email = (
                f"{transliterate(first)}.{transliterate(last)}{customer_id}@{rng.choice(DOMAINS)}"
            )
            rows[customer_id] = {
                "full_name": f"{first} {last}",
                "email": email,
                "city": rng.choice(CITIES),
                "created_at": self.random_time() - timedelta(days=365),
            }

        picker = Picker(rng, range(1, CUSTOMER_COUNT + 1))
        null_name = picker.take(NULL_FULL_NAME)
        for key in null_name:
            rows[key]["full_name"] = None
        self.defect("customers", "full_name", null_name, "null_required", True)

        empty_name = picker.take(EMPTY_FULL_NAME)
        for key in empty_name:
            rows[key]["full_name"] = ""
        self.defect("customers", "full_name", empty_name, "empty_string_instead_of_null", False)

        copies = []
        for group_count, group_size in DUPLICATE_GROUPS:
            for _ in range(group_count):
                # The lowest id keeps the value and counts as the original; the others are copies.
                original, *group_copies = picker.take(group_size)
                for key in group_copies:
                    rows[key]["email"] = rows[original]["email"]
                copies += group_copies
        self.defect("customers", "email", sorted(copies), "duplicate_email", True)

        invalid = picker.take(INVALID_EMAIL)
        breakers = [
            lambda e: e.replace("@", "."),
            lambda e: e.replace("@", "@@"),
            lambda e: e.split("@")[0] + "@",
            # Each broken address keeps the unique local part, so it is never also a duplicate.
            lambda e: e.replace(".", "!", 1),
            lambda e: e.replace(".", " ", 1),
            lambda e: e.split("@")[0] + "@" + e.split("@")[1].replace(".", ""),
            lambda e: e + ",",
        ]
        for index, key in enumerate(invalid):
            rows[key]["email"] = breakers[index % len(breakers)](rows[key]["email"])
        self.defect("customers", "email", invalid, "invalid_email_format", True)

        variants = picker.take(EMAIL_CASE_VARIANT)
        originals = picker.take(EMAIL_CASE_VARIANT)
        for key, original in zip(variants, originals, strict=True):
            local, domain = rows[original]["email"].split("@")
            rows[key]["email"] = f"{local.title()}@{domain.upper()}"
        self.defect("customers", "email", variants, "email_case_variant", False)

        with_plus = picker.take(EMAIL_WITH_PLUS)
        for key in with_plus:
            local, domain = rows[key]["email"].split("@")
            rows[key]["email"] = f"{local}+sklep@{domain}"
        self.boundary("customers", "email", with_plus, "email_with_plus")

        columns = ["customer_id", "full_name", "email", "city", "created_at"]
        self.tables["customers"] = (
            columns,
            [(key, *(rows[key][c] for c in columns[1:])) for key in sorted(rows)],
        )

    def normal_price(self) -> Decimal:
        return Decimal(self.rng.randrange(500, 50_000)) / 100

    def build_products(self) -> dict[int, Decimal]:
        rng = self.rng
        prices = {key: self.normal_price() for key in range(1, PRODUCT_COUNT + 1)}
        picker = Picker(rng, range(1, PRODUCT_COUNT + 1))

        negative = picker.take(NEGATIVE_PRICE)
        for key in negative:
            prices[key] = -self.normal_price()
        self.defect("products", "price", negative, "negative_price", True)

        too_high = picker.take(PRICE_10X)
        for key in too_high:
            prices[key] = prices[key] * 10
        self.defect("products", "price", too_high, "price_10x_in_range", False)

        at_minimum = picker.take(PRICE_AT_MINIMUM)
        for key in at_minimum:
            prices[key] = PRICE_MIN
        self.boundary("products", "price", at_minimum, "price_equal_to_minimum")

        rows = [
            (
                key,
                f"{rng.choice(PRODUCT_NOUNS)} {rng.choice(PRODUCT_ADJECTIVES)} {key}",
                rng.choice(CATEGORIES),
                prices[key],
            )
            for key in sorted(prices)
        ]
        self.tables["products"] = (["product_id", "name", "category", "price"], rows)
        return prices

    def build_orders_and_items(self, prices: dict[int, Decimal]) -> None:
        rng = self.rng
        orders = {}
        for order_id in range(1, ORDER_COUNT + 1):
            order_date = self.random_time()
            if rng.random() < 0.15:
                status, shipped = rng.choice(["pending", "cancelled"]), None
            else:
                status = rng.choice(STATUSES_SHIPPED)
                shipped = order_date + timedelta(hours=rng.randrange(2, 7 * 24))
            orders[order_id] = [rng.randrange(1, CUSTOMER_COUNT + 1), order_date, shipped, status]

        picker = Picker(rng, range(1, ORDER_COUNT + 1))
        null_date = picker.take(NULL_ORDER_DATE)
        for key in null_date:
            orders[key][1] = None
        self.defect("orders", "order_date", null_date, "null_required", True)

        before = picker.take(SHIPPED_BEFORE_ORDER)
        for key in before:
            orders[key][2] = orders[key][1] - timedelta(hours=rng.randrange(1, 72))
            orders[key][3] = rng.choice(STATUSES_SHIPPED)
        self.defect("orders", "shipped_date", before, "shipped_before_order", True)

        same_day = picker.take(SHIPPED_SAME_DAY)
        for key in same_day:
            orders[key][2] = orders[key][1]
            orders[key][3] = rng.choice(STATUSES_SHIPPED)
        self.boundary("orders", "shipped_date", same_day, "shipped_at_order_time")

        self.tables["orders"] = (
            ["order_id", "customer_id", "order_date", "shipped_date", "status"],
            [(key, *orders[key]) for key in sorted(orders)],
        )

        items = []
        for order_id in sorted(orders):
            for _ in range(rng.randrange(1, 5)):
                product_id = rng.randrange(1, PRODUCT_COUNT + 1)
                # Item prices are not monitored; a negative catalogue price is not copied.
                unit_price = abs(prices[product_id])
                items.append(
                    [len(items) + 1, order_id, product_id, rng.randrange(1, 6), unit_price]
                )

        orphans = Picker(rng, range(1, len(items) + 1)).take(ORPHAN_PRODUCT)
        for index, key in enumerate(orphans):
            items[key - 1][2] = MISSING_PRODUCT_BASE + index
        self.defect("order_items", "product_id", orphans, "orphan_product", True)

        self.tables["order_items"] = (
            ["order_item_id", "order_id", "product_id", "quantity", "unit_price"],
            [tuple(item) for item in items],
        )


DDL = """
CREATE TABLE customers (
    customer_id integer PRIMARY KEY,
    full_name text,
    email text,
    city text,
    created_at timestamp
);
CREATE TABLE products (
    product_id integer PRIMARY KEY,
    name text NOT NULL,
    category text,
    price numeric(10, 2)
);
CREATE TABLE orders (
    order_id integer PRIMARY KEY,
    customer_id integer,
    order_date timestamp,
    shipped_date timestamp,
    status text NOT NULL
);
CREATE TABLE order_items (
    order_item_id integer PRIMARY KEY,
    order_id integer NOT NULL,
    product_id integer,
    quantity integer NOT NULL,
    unit_price numeric(10, 2)
);
"""


def write_sql(path: Path, dataset: Dataset, seed: int) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write(f"-- Synthetic dataset dq_synthetic from generate_synthetic.py, seed {seed}.\n")
        out.write("SET client_encoding = 'UTF8';\nBEGIN;\n")
        out.write("DROP TABLE IF EXISTS order_items, orders, products, customers;\n")
        out.write(DDL.lstrip())
        for table in ("customers", "products", "orders", "order_items"):
            columns, rows = dataset.tables[table]
            for start in range(0, len(rows), INSERT_BATCH):
                batch = rows[start : start + INSERT_BATCH]
                values = ",\n".join(
                    "(" + ", ".join(sql_literal(value) for value in row) + ")" for row in batch
                )
                out.write(f"INSERT INTO {table} ({', '.join(columns)}) VALUES\n{values};\n")
        out.write("ANALYZE;\nCOMMIT;\n")


def write_csv(path: Path, header: list[str], rows: list[tuple]) -> None:
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(sorted(rows))


def summarize(dataset: Dataset) -> None:
    print("Rows:")
    for table, (_, rows) in dataset.tables.items():
        print(f"  {table}: {len(rows)}")
    counts: dict[tuple, int] = {}
    for table, column, _, defect_type, detectable in dataset.defects:
        key = (table, column, defect_type, detectable)
        counts[key] = counts.get(key, 0) + 1
    print("Defects (table.column, type, detectable, count):")
    for (table, column, defect_type, detectable), count in sorted(counts.items()):
        print(f"  {table}.{column}  {defect_type}  {detectable}  {count}")
    print(f"Boundary cases: {len(dataset.boundaries)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generates the synthetic dataset dq_synthetic.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    dataset = Dataset(args.seed)
    dataset.build()
    args.out.mkdir(parents=True, exist_ok=True)
    write_sql(args.out / "dq_synthetic.sql", dataset, args.seed)
    write_csv(
        args.out / "ground_truth.csv",
        ["table", "column", "row_key", "defect_type", "detectable"],
        dataset.defects,
    )
    write_csv(
        args.out / "boundary_cases.csv", ["table", "column", "row_key", "case"], dataset.boundaries
    )
    summarize(dataset)
    print(f"Written to {args.out}")


if __name__ == "__main__":
    main()
