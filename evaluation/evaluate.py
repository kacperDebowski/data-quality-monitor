"""Precision and recall of the rules on the synthetic dataset (Phase 4, step K4, ADR-019).

For every rule of the given connection the script fetches the keys of the rows the rule counts
as anomalies and compares them with ground_truth.csv written by generate_synthetic.py. The rows
come from the engine's own queries, so the conditions are not copied:
- null_check, regex, range and foreign_key: the engine's anomaly_query with the column list
  replaced by the row key (with_only_columns); the WHERE clause stays the engine's;
- custom_sql: the rule's own query of the form "SELECT COUNT(*) FROM ..." with COUNT(*) replaced
  by the row key; any other form is reported as unsupported;
- duplicate: the engine returns only COUNT(v) - COUNT(DISTINCT v), so the rows are matched as
  described in DUPLICATE_MATCHING, and their number is checked against the engine's count.

It also compares the counts with anomaly_count of the latest scored execution in the history and
recomputes the DQS as a weighted mean. Rules, the source address and the Fernet key come from the
application database and .env through the backend modules; nothing secret is printed.
Run with the backend virtual environment, from any directory:
    backend\\venv\\Scripts\\python.exe evaluation\\evaluate.py --connection-id <id>
"""

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

EVALUATION_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVALUATION_DIR.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import column, func, select, text  # noqa: E402

import models  # noqa: E402
import quality  # noqa: E402
from crypto import decrypt_connection_uri  # noqa: E402
from database import SessionLocal  # noqa: E402
from engine import get_strategy, source_table, without_trailing_semicolons  # noqa: E402
from introspection import TableName, verify_rule_identifiers  # noqa: E402
from source_db import source_session  # noqa: E402

DEFAULT_DATA_DIR = EVALUATION_DIR / "output" / "synthetic"
DEFAULT_RESULTS_DIR = EVALUATION_DIR / "results"
TOLERANCE = 1e-9

KEY_COLUMNS = {
    "public.customers": "customer_id",
    "public.products": "product_id",
    "public.orders": "order_id",
    "public.order_items": "order_item_id",
}

# Which ground-truth entries a rule is measured against: (table, check type or "custom_sql",
# target column) -> (column in ground_truth.csv, defect types). Undetectable types are included
# on purpose, so recall shows what the rule misses.
RULE_TARGETS = {
    ("public.customers", "null_check", "full_name"): (
        "full_name",
        {"null_required", "empty_string_instead_of_null"},
    ),
    ("public.orders", "null_check", "order_date"): ("order_date", {"null_required"}),
    ("public.customers", "duplicate", "email"): (
        "email",
        {"duplicate_email", "email_case_variant"},
    ),
    ("public.customers", "regex", "email"): ("email", {"invalid_email_format"}),
    ("public.products", "range", "price"): ("price", {"negative_price", "price_10x_in_range"}),
    ("public.order_items", "foreign_key", "product_id"): ("product_id", {"orphan_product"}),
    ("public.orders", "custom_sql", None): ("shipped_date", {"shipped_before_order"}),
}

DUPLICATE_MATCHING = (
    "Silnik liczy nadmiarowe kopie jako COUNT(v) - COUNT(DISTINCT v) i nie wskazuje wierszy. "
    "Wiersze z tą samą niepustą wartością (równość dokładna, z rozróżnieniem wielkości liter, "
    "jak w silniku) tworzą grupę; wiersz o najniższym kluczu jest oryginałem, a pozostałe są "
    "kopiami. Generator oznacza w ground_truth.csv kopie w ten sam sposób. Liczba kopii z tego "
    "dopasowania musi być równa liczbie anomalii z silnika."
)
COUNT_STAR = re.compile(r"^\s*SELECT\s+COUNT\s*\(\s*\*\s*\)\s+FROM\s+(.+)$", re.I | re.S)


class UnsupportedRule(Exception):
    pass


@dataclass
class RuleEvaluation:
    rule_id: int
    name: str
    kind: str
    target: str
    dimension: str
    weight: float
    is_active: bool
    truth_size: int = 0
    truth_detectable: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    precision: float | None = None
    recall: float | None = None
    recall_detectable: float | None = None
    engine_count: int | None = None
    rows_scanned: int | None = None
    history_count: int | None = None
    history_ratio: float | None = None
    history_status: str | None = None
    false_positives: dict[str, int] = field(default_factory=dict)
    missed: dict[str, int] = field(default_factory=dict)
    discrepancies: list[str] = field(default_factory=list)
    skipped: str | None = None


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def rule_kind(rule: models.ValidationRule) -> str:
    if rule.rule_type == models.RuleType.CUSTOM_SQL:
        return "custom_sql"
    return rule.check_type.value


def target_key(rule: models.ValidationRule) -> tuple[str, str, str | None]:
    table = TableName.parse(rule.target_table).qualified
    kind = rule_kind(rule)
    return table, kind, None if kind == "custom_sql" else rule.target_column


def duplicate_keys(connection, rule: models.ValidationRule, key: str) -> list[int]:
    target = source_table(rule.target_table, rule.target_column, key)
    value, key_column = target.c[rule.target_column], target.c[key]
    position = func.row_number().over(partition_by=value, order_by=key_column).label("position")
    copies = select(key_column.label("row_key"), position).where(value.is_not(None)).subquery()
    return list(connection.scalars(select(copies.c.row_key).where(copies.c.position > 1)))


def custom_sql_keys(connection, rule: models.ValidationRule, key: str) -> list[int]:
    match = COUNT_STAR.match(without_trailing_semicolons(rule.custom_sql))
    if not match:
        raise UnsupportedRule(
            "zapytanie custom_sql nie ma postaci SELECT COUNT(*) FROM ..., "
            "więc nie da się z niego odczytać kluczy wierszy"
        )
    return list(connection.scalars(text(f"SELECT {key} FROM {match.group(1)}")))


def anomaly_keys(connection, rule: models.ValidationRule, key: str) -> list[int]:
    kind = rule_kind(rule)
    if kind == "custom_sql":
        return custom_sql_keys(connection, rule, key)
    if kind == "duplicate":
        return duplicate_keys(connection, rule, key)
    query = get_strategy(rule).anomaly_query(rule)
    return list(connection.scalars(query.with_only_columns(column(key))))


def describe(entry: dict | None, boundary: dict | None) -> str:
    if entry is not None:
        return f"defekt {entry['defect_type']}"
    if boundary is not None:
        return f"wartość graniczna {boundary['case']}"
    return "wiersz poprawny"


def evaluate_rule(
    connection, rule, truth_rows: list[dict], boundaries: list[dict], latest
) -> RuleEvaluation:
    table, kind, target_column = target_key(rule)
    result = RuleEvaluation(
        rule_id=rule.id,
        name=rule.name,
        kind=kind,
        target=f"{table}.{rule.target_column}" if target_column else table,
        dimension=rule.dimension.value,
        weight=rule.weight,
        is_active=rule.is_active,
    )
    if latest is not None:
        result.history_count = latest.anomaly_count
        result.history_ratio = latest.anomaly_ratio
        result.history_status = latest.status.value
    mapping = RULE_TARGETS.get((table, kind, target_column))
    key = KEY_COLUMNS.get(table)
    if mapping is None or key is None:
        result.skipped = "brak przypisania reguły do typów defektów w ground_truth.csv"
        return result

    truth_column, defect_types = mapping
    short_table = table.split(".", 1)[1]
    truth = {
        int(row["row_key"]): row
        for row in truth_rows
        if row["table"] == short_table
        and row["column"] == truth_column
        and row["defect_type"] in defect_types
    }
    # Any ground-truth entry of the table, to name what a false positive actually is.
    other_defects = {int(row["row_key"]): row for row in truth_rows if row["table"] == short_table}
    boundary_rows = {int(row["row_key"]): row for row in boundaries if row["table"] == short_table}

    verify_rule_identifiers(connection, rule)
    try:
        keys = anomaly_keys(connection, rule, key)
    except UnsupportedRule as error:
        result.skipped = str(error)
        return result
    predicted = set(keys)
    strategy = get_strategy(rule)
    result.engine_count = strategy.count_anomalies(connection, rule)
    result.rows_scanned = strategy.count_rows(connection, rule)

    if len(keys) != len(predicted):
        result.discrepancies.append(f"zapytanie zwróciło powtórzone klucze ({len(keys)} wierszy)")
    if len(predicted) != result.engine_count:
        result.discrepancies.append(
            f"liczba kluczy ({len(predicted)}) różni się od liczby z silnika "
            f"({result.engine_count})"
        )
    if result.history_count is None:
        result.discrepancies.append("brak wykonania innego niż error w historii")
    elif result.history_count != result.engine_count:
        result.discrepancies.append(
            f"anomaly_count w historii ({result.history_count}) różni się od liczby z silnika "
            f"teraz ({result.engine_count}); dane źródła zmieniły się od ostatniego wykonania"
        )

    actual = set(truth)
    detectable = {key for key, row in truth.items() if row["detectable"] == "yes"}
    result.truth_size, result.truth_detectable = len(actual), len(detectable)
    result.tp = len(predicted & actual)
    result.fp = len(predicted - actual)
    result.fn = len(actual - predicted)
    result.precision = ratio(result.tp, result.tp + result.fp)
    result.recall = ratio(result.tp, len(actual))
    result.recall_detectable = ratio(len(predicted & detectable), len(detectable))
    for row_key in sorted(predicted - actual):
        label = describe(other_defects.get(row_key), boundary_rows.get(row_key))
        result.false_positives[label] = result.false_positives.get(label, 0) + 1
    for row_key in sorted(actual - predicted):
        label = truth[row_key]["defect_type"]
        result.missed[label] = result.missed.get(label, 0) + 1
    return result


def dimension_totals(results: list[RuleEvaluation]) -> dict[str, dict]:
    totals: dict[str, dict] = defaultdict(lambda: {"rules": 0, "tp": 0, "fp": 0, "fn": 0})
    for item in results:
        if item.skipped:
            continue
        total = totals[item.dimension]
        total["rules"] += 1
        for name in ("tp", "fp", "fn"):
            total[name] += getattr(item, name)
    for total in totals.values():
        total["precision"] = ratio(total["tp"], total["tp"] + total["fp"])
        total["recall"] = ratio(total["tp"], total["tp"] + total["fn"])
    return dict(sorted(totals.items()))


def latest_scored(db, rule_id: int):
    """Latest execution with a result; queried here, independently of quality.py."""
    history = models.RuleExecutionHistory
    return db.scalars(
        select(history)
        .where(
            history.rule_id == rule_id,
            history.status != models.ExecutionStatus.ERROR,
            history.anomaly_ratio.is_not(None),
        )
        .order_by(history.execution_time.desc(), history.id.desc())
        .limit(1)
    ).first()


def weighted_mean(pairs: list[tuple[float, float]]) -> float | None:
    weight = sum(w for _, w in pairs)
    return sum(score * w for score, w in pairs) / weight if weight else None


def dqs_check(db, connection_id: int, results: list[RuleEvaluation]) -> dict:
    active = [item for item in results if item.is_active]
    from_history = weighted_mean(
        [(1 - item.history_ratio, item.weight) for item in active if item.history_ratio is not None]
    )
    from_engine_now = weighted_mean(
        [
            (1 - item.engine_count / item.rows_scanned, item.weight)
            for item in active
            if item.engine_count is not None and item.rows_scanned
        ]
    )
    application = quality.compute_dqs(quality.scored_rules(db, connection_id)).dqs
    snapshot = db.scalars(
        select(models.DqsSnapshot)
        .where(models.DqsSnapshot.database_id == connection_id)
        .order_by(models.DqsSnapshot.computed_at.desc(), models.DqsSnapshot.id.desc())
        .limit(1)
    ).first()
    values = {
        "recomputed_from_history": from_history,
        "recomputed_from_engine_now": from_engine_now,
        "application_compute_dqs": application,
        "latest_snapshot": snapshot.dqs if snapshot else None,
    }
    discrepancies = []
    reference = values["recomputed_from_history"]
    for name, value in values.items():
        if name == "recomputed_from_history":
            continue
        if value is None or reference is None:
            discrepancies.append(f"{name}: brak wartości")
        elif not math.isclose(value, reference, abs_tol=TOLERANCE):
            discrepancies.append(f"{name} = {value:.6f}, przeliczony z historii = {reference:.6f}")
    return {"values": values, "discrepancies": discrepancies}


def percent(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.2f}%".replace(".", ",")


def number(value) -> str:
    return "–" if value is None else str(value)


def write_markdown(path: Path, report: dict) -> None:
    lines = [
        "# Ewaluacja reguł na zbiorze syntetycznym",
        "",
        f"Połączenie {report['connection']['id']} ({report['connection']['name']}), "
        f"wygenerowano {report['generated_at']} UTC skryptem `evaluation/evaluate.py`.",
        "",
        "## Reguły",
        "",
        "| Reguła | Typ | Cel | Wymiar | TP | FP | FN | Precision | Recall | Recall "
        "(wykrywalne) | Silnik | Historia | Status |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in report["rules"]:
        if item["skipped"]:
            lines.append(
                f"| {item['name']} | `{item['kind']}` | `{item['target']}` | "
                f"{item['dimension']} | pominięta: {item['skipped']} ||||||||| "
            )
            continue
        lines.append(
            f"| {item['name']} | `{item['kind']}` | `{item['target']}` | {item['dimension']} | "
            f"{item['tp']} | {item['fp']} | {item['fn']} | {percent(item['precision'])} | "
            f"{percent(item['recall'])} | {percent(item['recall_detectable'])} | "
            f"{number(item['engine_count'])} | {number(item['history_count'])} | "
            f"{number(item['history_status'])} |"
        )
    lines += ["", "Pominięte defekty (FN) i wyniki fałszywie dodatnie (FP) według rodzaju:", ""]
    for item in report["rules"]:
        if item["skipped"] or not (item["missed"] or item["false_positives"]):
            continue
        missed = ", ".join(f"{k}: {v}" for k, v in item["missed"].items()) or "brak"
        wrong = ", ".join(f"{k}: {v}" for k, v in item["false_positives"].items()) or "brak"
        lines.append(f"- {item['name']}: FN {missed}; FP {wrong}.")
    lines += [
        "",
        "## Wymiary (mikrouśrednianie)",
        "",
        "| Wymiar | Reguły | TP | FP | FN | Precision | Recall |",
        "|---|---|---|---|---|---|---|",
    ]
    for dimension, total in report["dimensions"].items():
        lines.append(
            f"| {dimension} | {total['rules']} | {total['tp']} | {total['fp']} | {total['fn']} | "
            f"{percent(total['precision'])} | {percent(total['recall'])} |"
        )
    dqs = report["dqs"]
    lines += [
        "",
        "## Data Quality Score",
        "",
        "| Źródło wartości | DQS |",
        "|---|---|",
        f"| Przeliczony z historii (średnia ważona 1 - anomaly_ratio) | "
        f"{percent(dqs['values']['recomputed_from_history'])} |",
        f"| Przeliczony z liczb silnika teraz | "
        f"{percent(dqs['values']['recomputed_from_engine_now'])} |",
        f"| `quality.compute_dqs` aplikacji | "
        f"{percent(dqs['values']['application_compute_dqs'])} |",
        f"| Ostatnia migawka DQS | {percent(dqs['values']['latest_snapshot'])} |",
        "",
        "## Rozbieżności",
        "",
    ]
    discrepancies = [
        f"{item['name']}: {text}" for item in report["rules"] for text in item["discrepancies"]
    ] + [f"DQS: {text}" for text in dqs["discrepancies"]]
    lines += [f"- {text}" for text in discrepancies] or ["Brak."]
    lines += ["", "## Metoda", "", f"Duplikaty: {DUPLICATE_MATCHING}", ""]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Precision and recall on dq_synthetic.")
    parser.add_argument("--connection-id", type=int, required=True)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_DIR, help="generator output")
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--name", default="synthetic_evaluation", help="result file name")
    args = parser.parse_args()

    truth_rows = read_csv(args.data / "ground_truth.csv")
    boundaries = read_csv(args.data / "boundary_cases.csv")
    with SessionLocal() as db:
        connection_row = db.get(models.DatabaseConnection, args.connection_id)
        if connection_row is None:
            sys.exit(f"Connection {args.connection_id} does not exist.")
        rules = db.scalars(
            select(models.ValidationRule)
            .where(models.ValidationRule.database_id == args.connection_id)
            .order_by(models.ValidationRule.id)
        ).all()
        uri = decrypt_connection_uri(connection_row.connection_uri_encrypted)
        with source_session(uri) as source:
            results = [
                evaluate_rule(source, rule, truth_rows, boundaries, latest_scored(db, rule.id))
                for rule in rules
            ]
        report = {
            "generated_at": datetime.now(UTC).replace(tzinfo=None, microsecond=0).isoformat(),
            "connection": {"id": connection_row.id, "name": connection_row.name},
            "rules": [asdict(item) for item in results],
            "dimensions": dimension_totals(results),
            "dqs": dqs_check(db, args.connection_id, results),
            "duplicate_matching": DUPLICATE_MATCHING,
        }

    args.results.mkdir(parents=True, exist_ok=True)
    json_path = args.results / f"{args.name}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(args.results / f"{args.name}.md", report)
    for item in results:
        if item.skipped:
            print(f"rule {item.rule_id} skipped: {item.skipped}")
        else:
            print(
                f"rule {item.rule_id} {item.kind} {item.target}: TP={item.tp} FP={item.fp} "
                f"FN={item.fn} engine={item.engine_count} history={item.history_count}"
            )
    print(f"DQS: {report['dqs']['values']}")
    problems = sum(len(item.discrepancies) for item in results) + len(
        report["dqs"]["discrepancies"]
    )
    print(f"Discrepancies: {problems}. Written to {json_path.parent}")


if __name__ == "__main__":
    main()
