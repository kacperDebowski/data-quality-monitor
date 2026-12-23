"""Results and scan times of the rules of one connection (Phase 4, step K5).

Reads the rules of the connection and their execution history from the application database
(through the backend modules and .env; nothing secret is printed) and writes for each rule the
latest result and the scan times (duration_ms: latest, median, maximum). Rules whose longest
scan reaches NEAR_LIMIT_SHARE of SOURCE_STATEMENT_TIMEOUT_SECONDS are marked as close to the
limit. The duration covers the anomaly query and the row count, as measured by the engine.
    backend\\venv\\Scripts\\python.exe evaluation\\olist_report.py --connection-id <id>
"""

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

EVALUATION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVALUATION_DIR.parent / "backend"))

from sqlalchemy import select  # noqa: E402

import models  # noqa: E402
from config import get_settings  # noqa: E402
from database import SessionLocal  # noqa: E402

DEFAULT_RESULTS_DIR = EVALUATION_DIR / "results"
NEAR_LIMIT_SHARE = 0.5


def rule_kind(rule: models.ValidationRule) -> str:
    if rule.rule_type == models.RuleType.CUSTOM_SQL:
        return "custom_sql"
    return rule.check_type.value


def summarize_rule(db, rule: models.ValidationRule, limit_ms: int) -> dict:
    history = models.RuleExecutionHistory
    executions = db.scalars(
        select(history)
        .where(history.rule_id == rule.id)
        .order_by(history.execution_time.desc(), history.id.desc())
    ).all()
    durations = [entry.duration_ms for entry in executions if entry.duration_ms is not None]
    latest = executions[0] if executions else None
    return {
        "rule_id": rule.id,
        "name": rule.name,
        "kind": rule_kind(rule),
        "target": ".".join(filter(None, [rule.target_table, rule.target_column])),
        "dimension": rule.dimension.value,
        "max_anomaly_ratio": rule.max_anomaly_ratio,
        "weight": rule.weight,
        "is_active": rule.is_active,
        "executions": len(executions),
        "errors": sum(1 for entry in executions if entry.status == models.ExecutionStatus.ERROR),
        "latest": None
        if latest is None
        else {
            "execution_time": latest.execution_time.isoformat(),
            "status": latest.status.value,
            "anomaly_count": latest.anomaly_count,
            "rows_scanned": latest.rows_scanned,
            "anomaly_ratio": latest.anomaly_ratio,
            "error_message": latest.error_message,
        },
        "duration_ms": {
            "latest": durations[0] if durations else None,
            "median": statistics.median(durations) if durations else None,
            "max": max(durations) if durations else None,
        },
        "near_limit": bool(durations) and max(durations) >= NEAR_LIMIT_SHARE * limit_ms,
    }


def percent(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.4f}%".replace(".", ",")


def milliseconds(value) -> str:
    return "–" if value is None else f"{value:g}".replace(".", ",")


def write_markdown(path: Path, report: dict) -> None:
    limit_s = report["statement_timeout_seconds"]
    lines = [
        f"# Wyniki reguł: {report['connection']['name']}",
        "",
        f"Połączenie {report['connection']['id']}, wygenerowano {report['generated_at']} UTC "
        "skryptem `evaluation/olist_report.py`. Czas to `duration_ms` z historii wykonań "
        f"(zapytanie o anomalie i liczba rekordów). Limit `statement_timeout`: {limit_s} s; "
        f"za bliskie limitu uznano zapytania, których najdłuższy skan osiągnął "
        f"{NEAR_LIMIT_SHARE:.0%} limitu.",
        "",
        "| Reguła | Typ | Cel | Status | Anomalie | Rekordy | Odsetek | Próg | Wykonania "
        "| Czas ost. [ms] | Mediana [ms] | Maks. [ms] |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in report["rules"]:
        latest = item["latest"] or {}
        durations = item["duration_ms"]
        lines.append(
            f"| {item['name']} | `{item['kind']}` | `{item['target']}` | "
            f"{latest.get('status', 'brak wykonań')} | {latest.get('anomaly_count', '–')} | "
            f"{latest.get('rows_scanned', '–')} | {percent(latest.get('anomaly_ratio'))} | "
            f"{percent(item['max_anomaly_ratio'])} | {item['executions']} | "
            f"{milliseconds(durations['latest'])} | {milliseconds(durations['median'])} | "
            f"{milliseconds(durations['max'])} |"
        )
    near = [item["name"] for item in report["rules"] if item["near_limit"]]
    errors = [item for item in report["rules"] if item["errors"]]
    lines += [
        "",
        f"DQS (ostatnia migawka): {percent(report['latest_dqs'])}",
        "",
        "Zapytania bliskie limitu: " + (", ".join(near) if near else "brak") + ".",
        "",
        "Wykonania z błędem: "
        + (", ".join(f"{item['name']} ({item['errors']})" for item in errors) or "brak")
        + ".",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Results and scan times of a connection's rules.")
    parser.add_argument("--connection-id", type=int, required=True)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--name", default="olist_results", help="result file name")
    args = parser.parse_args()

    limit_s = get_settings().source_statement_timeout_seconds
    with SessionLocal() as db:
        connection = db.get(models.DatabaseConnection, args.connection_id)
        if connection is None:
            sys.exit(f"Connection {args.connection_id} does not exist.")
        rules = db.scalars(
            select(models.ValidationRule)
            .where(models.ValidationRule.database_id == args.connection_id)
            .order_by(models.ValidationRule.id)
        ).all()
        snapshot = db.scalars(
            select(models.DqsSnapshot)
            .where(models.DqsSnapshot.database_id == args.connection_id)
            .order_by(models.DqsSnapshot.computed_at.desc(), models.DqsSnapshot.id.desc())
            .limit(1)
        ).first()
        report = {
            "generated_at": datetime.now(UTC).replace(tzinfo=None, microsecond=0).isoformat(),
            "connection": {"id": connection.id, "name": connection.name},
            "statement_timeout_seconds": limit_s,
            "near_limit_share": NEAR_LIMIT_SHARE,
            "latest_dqs": snapshot.dqs if snapshot else None,
            "rules": [summarize_rule(db, rule, limit_s * 1000) for rule in rules],
        }

    args.results.mkdir(parents=True, exist_ok=True)
    (args.results / f"{args.name}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_markdown(args.results / f"{args.name}.md", report)
    for item in report["rules"]:
        latest = item["latest"] or {}
        print(
            f"{item['name']}: {latest.get('status')} anomalies={latest.get('anomaly_count')} "
            f"max_ms={item['duration_ms']['max']}{' NEAR LIMIT' if item['near_limit'] else ''}"
        )
    print(f"Written to {args.results}")


if __name__ == "__main__":
    main()
