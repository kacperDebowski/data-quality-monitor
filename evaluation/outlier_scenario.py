"""Controlled scenario for the statistical outlier detection (Phase 4, step K4, ADR-039).

The script changes data in dq_synthetic between executions and runs the rules through the
running API and Celery worker, as the application does. It uses its own table outlier_probe
(1000 rows, columns a, b and c), so the tables of the synthetic dataset stay intact, and three
null_check rules on a separate connection that the author creates in the UI, so the scenario
does not affect the DQS of the synthetic source.

Each rule gets --history executions with a known share of NULLs, then one control execution:
- spike (a): about 2% with small noise, then 10%: is_outlier, z > 3, a statistical_outlier
  notification;
- improvement (b): about 5% with small noise, then 0.5%: negative z, no outlier, no notification;
- flat (c): exactly 2%, then 4%: is_outlier with an empty zscore (constant history).
The z-score is recomputed independently from the ratios returned by the API.

Passwords (source database owner, application user) are read with getpass. Rules from an earlier
run of the script (names starting with RULE_PREFIX) are deleted with their history first.
    backend\\venv\\Scripts\\python.exe evaluation\\outlier_scenario.py --connection-id <id>
        --email <steward or admin> --owner <owner of dq_synthetic>
"""

import argparse
import getpass
import json
import math
import random
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

EVALUATION_DIR = Path(__file__).resolve().parent
DEFAULT_RESULTS_DIR = EVALUATION_DIR / "results"

PROBE_TABLE = "outlier_probe"
PROBE_ROWS = 1000
RULE_PREFIX = "Scenariusz odchyleń: "
# Same parameters as backend/alerts.py (ADR-039); repeated here so the check is independent.
WINDOW = 20
MIN_HISTORY = 5
THRESHOLD = 3.0
SEED = 20261223
POLL_SECONDS = 0.5
POLL_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class Case:
    key: str
    column: str
    title: str
    base_nulls: int
    noise: int
    control_nulls: int
    expect_outlier: bool
    expect_zscore: str  # "positive", "negative" or "empty"


CASES = (
    Case("spike", "a", "skok", 20, 1, 100, True, "positive"),
    Case("improvement", "b", "poprawa", 50, 1, 5, False, "negative"),
    Case("flat", "c", "stała historia i wzrost", 20, 0, 40, True, "empty"),
)


@dataclass
class CaseResult:
    case: str
    title: str
    rule_id: int
    null_counts: list[int]
    ratios: list[float] = field(default_factory=list)
    api_zscores: list[float | None] = field(default_factory=list)
    api_outliers: list[bool] = field(default_factory=list)
    expected_zscores: list[float | None] = field(default_factory=list)
    expected_outliers: list[bool] = field(default_factory=list)
    outlier_notifications: int = 0
    checks: dict[str, bool] = field(default_factory=dict)


def null_plan(case: Case, history: int, rng: random.Random) -> list[int]:
    """NULL counts for the history runs followed by the control run."""
    # A fixed cycle first, so the earliest window is never constant for a noisy case.
    cycle = [0, 1, -1]
    counts = []
    for index in range(history):
        step = cycle[index % 3] if index < 6 else rng.choice([-1, 0, 1])
        counts.append(case.base_nulls + step * case.noise)
    return counts + [case.control_nulls]


def detect(value: float, previous: list[float]) -> tuple[float | None, bool]:
    """z-score of value against the previous scored ratios, newest last (ADR-039)."""
    history = previous[-WINDOW:]
    if len(history) < MIN_HISTORY:
        return None, False
    mean = statistics.fmean(history)
    deviation = statistics.stdev(history)
    if deviation == 0:
        if value == mean:
            return 0.0, False
        return None, value > mean
    zscore = (value - mean) / deviation
    return zscore, zscore > THRESHOLD


def expected_series(ratios: list[float]) -> tuple[list[float | None], list[bool]]:
    zscores, outliers = [], []
    for index, value in enumerate(ratios):
        zscore, outlier = detect(value, ratios[:index])
        zscores.append(zscore)
        outliers.append(outlier)
    return zscores, outliers


def same_zscore(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return math.isclose(left, right, rel_tol=1e-6, abs_tol=1e-9)


def evaluate_case(case: Case, result: CaseResult) -> None:
    result.expected_zscores, result.expected_outliers = expected_series(result.ratios)
    control_z, control_outlier = result.api_zscores[-1], result.api_outliers[-1]
    zscore_ok = {
        "positive": control_z is not None and control_z > THRESHOLD,
        "negative": control_z is not None and control_z < 0,
        "empty": control_z is None,
    }[case.expect_zscore]
    result.checks = {
        "historia bez odchyleń": not any(result.api_outliers[:-1]),
        "is_outlier wykonania kontrolnego zgodny z oczekiwanym": control_outlier
        == case.expect_outlier,
        f"zscore wykonania kontrolnego: {case.expect_zscore}": zscore_ok,
        "zscore z API równy przeliczonemu": all(
            same_zscore(api, expected)
            for api, expected in zip(result.api_zscores, result.expected_zscores, strict=True)
        ),
        "is_outlier z API równy przeliczonemu": result.api_outliers == result.expected_outliers,
        "powiadomienia statistical_outlier zgodne": result.outlier_notifications
        == (1 if case.expect_outlier else 0),
    }


class Api:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None

    def request(self, method: str, path: str, body=None, form=None, params=None):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json"}
        data = None
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise SystemExit(f"{method} {path}: HTTP {error.code} {detail}") from None
        return json.loads(payload) if payload else None

    def login(self, email: str, password: str) -> None:
        token = self.request("POST", "/auth/login", form={"username": email, "password": password})
        self.token = token["access_token"]


def prepare_probe(owner_url, reader_role: str) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(owner_url)
    with engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS public.{PROBE_TABLE}"))
        connection.execute(
            text(
                f"CREATE TABLE public.{PROBE_TABLE} "
                "(id integer PRIMARY KEY, a text, b text, c text)"
            )
        )
        connection.execute(
            text(
                f"INSERT INTO public.{PROBE_TABLE} "
                "SELECT g, 'x', 'x', 'x' FROM generate_series(1, :rows) g"
            ),
            {"rows": PROBE_ROWS},
        )
        if reader_role:
            connection.execute(text(f"GRANT SELECT ON public.{PROBE_TABLE} TO {reader_role}"))
    engine.dispose()


def set_nulls(engine, counts: dict[str, int]) -> None:
    from sqlalchemy import text

    # Column names come from CASES, never from input.
    assignments = ", ".join(
        f"{column} = CASE WHEN id <= :{column} THEN NULL ELSE 'x' END" for column in counts
    )
    with engine.begin() as connection:
        connection.execute(text(f"UPDATE public.{PROBE_TABLE} SET {assignments}"), counts)


def replace_rules(api: Api, connection_id: int) -> dict[str, int]:
    rules = api.request("GET", "/rules/", params={"database_id": connection_id})
    for rule in rules:
        if rule["name"].startswith(RULE_PREFIX):
            api.request("DELETE", f"/rules/{rule['id']}")
            print(f"Deleted rule {rule['id']} of an earlier run.")
    rule_ids = {}
    for case in CASES:
        created = api.request(
            "POST",
            "/rules/",
            body={
                "database_id": connection_id,
                "name": RULE_PREFIX + case.title,
                "target_table": f"public.{PROBE_TABLE}",
                "target_column": case.column,
                "check_type": "null_check",
                # The threshold is 100%, so only the statistical detection can raise an alert.
                "max_anomaly_ratio": 1,
            },
        )
        rule_ids[case.key] = created["id"]
    return rule_ids


def execute_and_wait(api: Api, rule_id: int, runs_before: int) -> dict:
    api.request("POST", f"/rules/{rule_id}/execute")
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        history = api.request("GET", f"/rules/{rule_id}/history", params={"limit": 500})
        if len(history) > runs_before:
            return history[0]
        time.sleep(POLL_SECONDS)
    raise SystemExit(
        f"Rule {rule_id}: no execution within {POLL_TIMEOUT_SECONDS} s; is the worker running?"
    )


def decimal(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def write_markdown(path: Path, report: dict) -> None:
    lines = [
        "# Scenariusz detekcji statystycznej",
        "",
        f"Połączenie {report['connection_id']}, wygenerowano {report['generated_at']} UTC skryptem "
        f"`evaluation/outlier_scenario.py`. Tabela `{PROBE_TABLE}` ({PROBE_ROWS} wierszy), "
        f"{report['history']} wykonań historii i wykonanie kontrolne na regułę; z-score względem "
        f"{WINDOW} poprzednich wykonań, minimum {MIN_HISTORY}, próg {THRESHOLD:g} (ADR-039).",
        "",
        "| Scenariusz | Historia (odsetek NULL) | Kontrolne | z-score (API) | is_outlier | "
        "Powiadomienia | Wynik |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in report["cases"]:
        history = item["ratios"][:-1]
        z = item["api_zscores"][-1]
        lines.append(
            f"| {item['title']} | {decimal(min(history) * 100, 1)}–"
            f"{decimal(max(history) * 100, 1)}% | {decimal(item['ratios'][-1] * 100, 1)}% | "
            f"{'pusty' if z is None else decimal(z, 2)} | "
            f"{'tak' if item['api_outliers'][-1] else 'nie'} | {item['outlier_notifications']} | "
            f"{'zgodny' if all(item['checks'].values()) else 'NIEZGODNY'} |"
        )
    lines += ["", "Kontrole:", ""]
    for item in report["cases"]:
        for name, ok in item["checks"].items():
            lines.append(f"- {item['title']}: {name}: {'tak' if ok else 'NIE'}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Statistical outlier scenario on dq_synthetic.")
    parser.add_argument("--connection-id", type=int, required=True, help="scenario connection")
    parser.add_argument("--email", required=True, help="steward or admin account of the app")
    parser.add_argument("--owner", required=True, help="owner account of dq_synthetic")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5433)
    parser.add_argument("--database", default="dq_synthetic")
    parser.add_argument("--reader-role", default="dq_reader", help="role granted SELECT; '' skips")
    parser.add_argument("--history", type=int, default=12)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_DIR)
    args = parser.parse_args()
    if args.history < MIN_HISTORY + 1:
        parser.error(f"--history must be at least {MIN_HISTORY + 1}")

    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    owner_url = URL.create(
        "postgresql+pg8000",
        username=args.owner,
        password=getpass.getpass(f"Password of {args.owner} on {args.database}: "),
        host=args.host,
        port=args.port,
        database=args.database,
    )
    api = Api(args.api)
    api.login(args.email, getpass.getpass(f"Application password of {args.email}: "))
    api.request("GET", f"/connections/{args.connection_id}")

    prepare_probe(owner_url, args.reader_role)
    rule_ids = replace_rules(api, args.connection_id)
    rng = random.Random(SEED)
    plans = {case.key: null_plan(case, args.history, rng) for case in CASES}
    results = {
        case.key: CaseResult(case.key, case.title, rule_ids[case.key], plans[case.key])
        for case in CASES
    }
    notifications_before = {
        item["id"]
        for item in api.request(
            "GET", "/notifications/", params={"database_id": args.connection_id, "limit": 500}
        )
    }

    engine = create_engine(owner_url)
    try:
        for run in range(args.history + 1):
            set_nulls(engine, {case.column: plans[case.key][run] for case in CASES})
            for case in CASES:
                result = results[case.key]
                entry = execute_and_wait(api, result.rule_id, run)
                if entry["status"] == "error":
                    raise SystemExit(f"Rule {result.rule_id}: {entry['error_message']}")
                result.ratios.append(entry["anomaly_ratio"])
                result.api_zscores.append(entry["zscore"])
                result.api_outliers.append(entry["is_outlier"])
            print(f"Run {run + 1}/{args.history + 1} done.")
    finally:
        engine.dispose()

    notifications = api.request(
        "GET", "/notifications/", params={"database_id": args.connection_id, "limit": 500}
    )
    for item in notifications:
        if item["id"] in notifications_before or item["kind"] != "statistical_outlier":
            continue
        for result in results.values():
            if item["rule_id"] == result.rule_id:
                result.outlier_notifications += 1
    for case in CASES:
        evaluate_case(case, results[case.key])

    report = {
        "generated_at": datetime.now(UTC).replace(tzinfo=None, microsecond=0).isoformat(),
        "connection_id": args.connection_id,
        "history": args.history,
        "parameters": {"window": WINDOW, "min_history": MIN_HISTORY, "threshold": THRESHOLD},
        "cases": [asdict(results[case.key]) for case in CASES],
    }
    args.results.mkdir(parents=True, exist_ok=True)
    (args.results / "outlier_scenario.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_markdown(args.results / "outlier_scenario.md", report)
    for item in report["cases"]:
        verdict = "OK" if all(item["checks"].values()) else "MISMATCH"
        print(f"{item['case']}: control z={item['api_zscores'][-1]} {verdict}")
    print(f"Written to {args.results}")


if __name__ == "__main__":
    main()
