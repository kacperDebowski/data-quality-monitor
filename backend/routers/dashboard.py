from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_connection_or_404, get_current_user, time_range_filters
from quality import (
    TrendBucket,
    anomalies_by_category,
    bucketed_snapshots,
    compute_dqs,
    quality_by,
    scored_rules,
    status_counts,
)

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get(
    "/connections/{connection_id}/dashboard",
    response_model=schemas.DashboardResponse,
    tags=["Dashboard"],
)
def read_dashboard(connection_id: int, db: Session = Depends(get_db)):
    """Zwraca DQS, wyniki per wymiar, liczniki statusów i rozkład kategorii błędów."""
    get_connection_or_404(db, connection_id)
    rules = scored_rules(db, connection_id)
    result = compute_dqs(rules)
    last_execution_time = db.scalar(
        select(func.max(models.RuleExecutionHistory.execution_time))
        .join(models.ValidationRule)
        .where(models.ValidationRule.database_id == connection_id)
    )
    return schemas.DashboardResponse(
        connection_id=connection_id,
        dqs=result.dqs,
        dimension_scores=result.dimension_scores,
        rules_total=len(rules),
        rules_scored=sum(1 for item in rules if item.execution is not None),
        status_counts=schemas.StatusCounts(**status_counts(db, connection_id)),
        anomalies_by_category=anomalies_by_category(rules),
        last_execution_time=last_execution_time,
    )


@router.get(
    "/connections/{connection_id}/dqs/trend",
    response_model=list[schemas.DqsSnapshotResponse],
    tags=["Dashboard"],
)
def read_dqs_trend(
    connection_id: int,
    date_from: datetime | None = Query(None, alias="from"),
    date_to: datetime | None = Query(None, alias="to"),
    bucket: TrendBucket | None = Query(
        None,
        description="Jeden punkt na godzinę lub dzień UTC: ostatnia migawka przedziału i dqs_min",
    ),
    db: Session = Depends(get_db),
):
    """Zwraca historię Data Quality Score (od najstarszych), opcjonalnie zagregowaną."""
    get_connection_or_404(db, connection_id)
    snapshot = models.DqsSnapshot
    conditions = [
        snapshot.database_id == connection_id,
        *time_range_filters(snapshot.computed_at, date_from, date_to),
    ]
    if bucket is not None:
        return [
            schemas.DqsSnapshotResponse(
                computed_at=item.computed_at,
                dqs=item.dqs,
                dimension_scores=item.dimension_scores,
                dqs_min=dqs_min,
            )
            for item, dqs_min in bucketed_snapshots(db, conditions, bucket)
        ]
    query = select(snapshot).where(*conditions).order_by(snapshot.computed_at, snapshot.id)
    return list(db.scalars(query))


@router.get(
    "/connections/{connection_id}/quality",
    response_model=list[schemas.QualityGroupResponse],
    tags=["Dashboard"],
)
def read_quality(
    connection_id: int,
    level: Literal["table", "column"] = "table",
    db: Session = Depends(get_db),
):
    """Zwraca wyniki jakości zagregowane per tabela lub per kolumna."""
    get_connection_or_404(db, connection_id)
    return quality_by(scored_rules(db, connection_id), level)


@router.get(
    "/connections/{connection_id}/executions",
    response_model=schemas.ExecutionLogResponse,
    tags=["Dashboard"],
)
def read_executions(
    connection_id: int,
    status: models.ExecutionStatus | None = None,
    rule_id: int | None = None,
    date_from: datetime | None = Query(None, alias="from"),
    date_to: datetime | None = Query(None, alias="to"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Zwraca logi wykonań reguł bazy (od najnowszych) z filtrem statusu i paginacją."""
    get_connection_or_404(db, connection_id)
    history, rule = models.RuleExecutionHistory, models.ValidationRule
    filters = [
        rule.database_id == connection_id,
        *time_range_filters(history.execution_time, date_from, date_to),
    ]
    if status is not None:
        filters.append(history.status == status)
    if rule_id is not None:
        filters.append(history.rule_id == rule_id)

    base = select(history, rule).join(rule, rule.id == history.rule_id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(
        base.order_by(history.execution_time.desc(), history.id.desc()).limit(limit).offset(offset)
    ).all()
    items = [
        schemas.ExecutionLogEntry(
            **schemas.RuleExecutionHistoryResponse.model_validate(execution).model_dump(),
            rule_name=execution_rule.name,
            rule_type=execution_rule.rule_type,
            check_type=execution_rule.check_type,
            dimension=execution_rule.dimension,
            target_table=execution_rule.target_table,
            target_column=execution_rule.target_column,
        )
        for execution, execution_rule in rows
    ]
    return schemas.ExecutionLogResponse(total=total, items=items)
