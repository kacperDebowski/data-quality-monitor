"""Data Quality Score and aggregated rule results (ADR-012, ADR-022).

Every active rule contributes its latest execution that produced a result, i.e. the latest one
that is not ERROR. A rule score is 1 - anomaly_ratio; DQS and dimension scores are weighted means
sum(w * score) / sum(w) over the rules that have such an execution.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import (
    DqsSnapshot,
    ExecutionStatus,
    QualityDimension,
    RuleExecutionHistory,
    RuleType,
    ValidationRule,
)

CUSTOM_SQL_CATEGORY = RuleType.CUSTOM_SQL.value
QualityLevel = Literal["table", "column"]
TrendBucket = Literal["hour", "day"]


@dataclass(frozen=True)
class ScoredRule:
    rule: ValidationRule
    execution: RuleExecutionHistory | None

    @property
    def score(self) -> float | None:
        return None if self.execution is None else 1 - self.execution.anomaly_ratio


@dataclass(frozen=True)
class DqsResult:
    dqs: float | None
    dimension_scores: dict[QualityDimension, float]


@dataclass
class QualityGroup:
    target_table: str
    target_column: str | None
    rules: list[ScoredRule] = field(default_factory=list)

    @property
    def score(self) -> float | None:
        return weighted_score(self.rules)

    @property
    def rules_total(self) -> int:
        return len(self.rules)

    @property
    def rules_scored(self) -> int:
        return sum(1 for item in self.rules if item.execution is not None)

    @property
    def failed_rules(self) -> int:
        return sum(
            1
            for item in self.rules
            if item.execution is not None and item.execution.status == ExecutionStatus.FAILED
        )

    @property
    def anomaly_count(self) -> int:
        return sum(item.execution.anomaly_count for item in self.rules if item.execution)


def weighted_score(rules: Iterable[ScoredRule]) -> float | None:
    scored = [item for item in rules if item.score is not None]
    if not scored:
        return None
    total_weight = sum(item.rule.weight for item in scored)
    return sum(item.rule.weight * item.score for item in scored) / total_weight


def active_rules(db: Session, database_id: int) -> list[ValidationRule]:
    query = (
        select(ValidationRule)
        .where(ValidationRule.database_id == database_id, ValidationRule.is_active.is_(True))
        .order_by(ValidationRule.id)
    )
    return list(db.scalars(query))


def _latest_per_rule(
    db: Session, conditions: list, join_rules: bool
) -> dict[int, RuleExecutionHistory]:
    # One query for any number of rules; ix_rule_execution_history_rule_time serves the window.
    ranked = select(
        RuleExecutionHistory.id,
        func.row_number()
        .over(
            partition_by=RuleExecutionHistory.rule_id,
            order_by=(
                RuleExecutionHistory.execution_time.desc(),
                RuleExecutionHistory.id.desc(),
            ),
        )
        .label("position"),
    )
    if join_rules:
        ranked = ranked.join(ValidationRule, ValidationRule.id == RuleExecutionHistory.rule_id)
    ranked = ranked.where(*conditions).subquery()
    query = (
        select(RuleExecutionHistory)
        .join(ranked, ranked.c.id == RuleExecutionHistory.id)
        .where(ranked.c.position == 1)
    )
    return {execution.rule_id: execution for execution in db.scalars(query)}


def latest_executions(
    db: Session, database_id: int, scored_only: bool
) -> dict[int, RuleExecutionHistory]:
    conditions = [ValidationRule.database_id == database_id, ValidationRule.is_active.is_(True)]
    if scored_only:
        # ERROR runs have no result (ADR-022); rows migrated without rows_scanned have no ratio.
        conditions += [
            RuleExecutionHistory.status != ExecutionStatus.ERROR,
            RuleExecutionHistory.anomaly_ratio.is_not(None),
        ]
    return _latest_per_rule(db, conditions, join_rules=True)


def latest_executions_of_rules(
    db: Session, rule_ids: Iterable[int]
) -> dict[int, RuleExecutionHistory]:
    """Last execution of any status (ERROR included) for each of the given rules (ADR-041)."""
    ids = list(rule_ids)
    if not ids:
        return {}
    return _latest_per_rule(db, [RuleExecutionHistory.rule_id.in_(ids)], join_rules=False)


def scored_rules(db: Session, database_id: int) -> list[ScoredRule]:
    latest = latest_executions(db, database_id, scored_only=True)
    return [ScoredRule(rule, latest.get(rule.id)) for rule in active_rules(db, database_id)]


def compute_dqs(rules: list[ScoredRule]) -> DqsResult:
    by_dimension: dict[QualityDimension, list[ScoredRule]] = defaultdict(list)
    for item in rules:
        by_dimension[item.rule.dimension].append(item)
    dimension_scores = {
        dimension: score
        for dimension, items in by_dimension.items()
        if (score := weighted_score(items)) is not None
    }
    return DqsResult(weighted_score(rules), dimension_scores)


def record_snapshot(db: Session, database_id: int) -> DqsSnapshot | None:
    result = compute_dqs(scored_rules(db, database_id))
    if result.dqs is None:
        return None
    snapshot = DqsSnapshot(
        database_id=database_id,
        dqs=result.dqs,
        dimension_scores={
            dimension.value: score for dimension, score in result.dimension_scores.items()
        },
    )
    db.add(snapshot)
    db.commit()
    return snapshot


def status_counts(db: Session, database_id: int) -> dict[str, int]:
    """Active rules by the status of their latest execution, ERROR included."""
    latest = latest_executions(db, database_id, scored_only=False)
    counts = {status.value: 0 for status in ExecutionStatus} | {"never_run": 0}
    for rule in active_rules(db, database_id):
        execution = latest.get(rule.id)
        counts[execution.status.value if execution else "never_run"] += 1
    return counts


def anomalies_by_category(rules: list[ScoredRule]) -> dict[str, int]:
    """Anomalies from the latest scored executions, by check type (CUSTOM_SQL as its own)."""
    counts: dict[str, int] = {}
    for item in rules:
        category = item.rule.check_type.value if item.rule.check_type else CUSTOM_SQL_CATEGORY
        anomalies = item.execution.anomaly_count if item.execution else 0
        counts[category] = counts.get(category, 0) + anomalies
    return counts


def quality_by(rules: list[ScoredRule], level: QualityLevel) -> list[QualityGroup]:
    groups: dict[tuple[str, str | None], QualityGroup] = {}
    for item in rules:
        column = item.rule.target_column if level == "column" else None
        key = (item.rule.target_table, column)
        if key not in groups:
            groups[key] = QualityGroup(item.rule.target_table, column)
        groups[key].rules.append(item)
    return sorted(
        groups.values(), key=lambda group: (group.target_table, group.target_column or "")
    )


def bucketed_snapshots(
    db: Session, conditions: list, bucket: TrendBucket
) -> list[tuple[DqsSnapshot, float]]:
    """Last snapshot of each UTC hour or day with the minimum DQS of that interval (ADR-041).

    computed_at stays the time of the chosen snapshot, not the start of the interval; dqs_min keeps
    a short drop below the alert threshold visible on a chart with one point per interval.
    """
    # computed_at is naive UTC, so date_trunc yields UTC intervals; bucket is a bound parameter.
    interval = func.date_trunc(bucket, DqsSnapshot.computed_at)
    ranked = (
        select(
            DqsSnapshot.id,
            func.row_number()
            .over(
                partition_by=interval,
                order_by=(DqsSnapshot.computed_at.desc(), DqsSnapshot.id.desc()),
            )
            .label("position"),
            func.min(DqsSnapshot.dqs).over(partition_by=interval).label("dqs_min"),
        )
        .where(*conditions)
        .subquery()
    )
    query = (
        select(DqsSnapshot, ranked.c.dqs_min)
        .join(ranked, ranked.c.id == DqsSnapshot.id)
        .where(ranked.c.position == 1)
        .order_by(DqsSnapshot.computed_at, DqsSnapshot.id)
    )
    return [(snapshot, dqs_min) for snapshot, dqs_min in db.execute(query)]
