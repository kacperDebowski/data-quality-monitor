from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from celery_worker import (
    QUEUE_UNAVAILABLE_MESSAGE,
    QueueUnavailableError,
    execute_validation_rule,
    first_run_at,
    publish_from_request,
)
from database import get_db
from dependencies import (
    connected_source,
    get_connection_or_404,
    get_current_user,
    get_rule_or_404,
    rule_editors,
    time_range_filters,
)
from engine import RuleDefinitionError, validate_rule_definition
from introspection import IdentifierError, TableName, verify_rule_identifiers
from quality import latest_executions_of_rules

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.post(
    "/rules/",
    response_model=schemas.ValidationRuleResponse,
    tags=["Rules"],
    dependencies=[rule_editors],
)
def create_rule(rule: schemas.ValidationRuleCreate, db: Session = Depends(get_db)):
    """Dodaje nową regułę walidacyjną."""
    db_connection = get_connection_or_404(db, rule.database_id)
    with connected_source(db_connection) as source:
        try:
            resolved = verify_rule_identifiers(source, rule)
            # Patterns and SQL are checked once here; PATCH cannot change them (ADR-035).
            validate_rule_definition(source, rule)
        except (IdentifierError, RuleDefinitionError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    values = rule.model_dump()
    # Stored schema-qualified, so the rule keeps pointing at the table that was verified.
    values["target_table"] = resolved.target_table
    if resolved.ref_table:
        values["parameters"] = {**values["parameters"], "ref_table": resolved.ref_table}
    db_rule = models.ValidationRule(**values)
    db_rule.next_run_at = first_run_at(db_rule)
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)
    return db_rule


@router.get("/rules/", response_model=list[schemas.ValidationRuleListItem], tags=["Rules"])
def read_rules(
    skip: int = 0,
    limit: int = 100,
    database_id: int | None = None,
    table: str | None = Query(
        None, description="Tabela docelowa; nazwa bez schematu oznacza schemat public"
    ),
    dimension: models.QualityDimension | None = None,
    is_active: bool | None = None,
    db: Session = Depends(get_db),
):
    """Zwraca listę reguł (z ostatnim wykonaniem) z filtrem bazy, tabeli, wymiaru i aktywności."""
    rule = models.ValidationRule
    filters = []
    if database_id is not None:
        filters.append(rule.database_id == database_id)
    if table is not None:
        # Rules store schema-qualified names, so the filter is resolved the same way.
        filters.append(rule.target_table == TableName.parse(table).qualified)
    if dimension is not None:
        filters.append(rule.dimension == dimension)
    if is_active is not None:
        filters.append(rule.is_active.is_(is_active))
    query = select(rule).where(*filters).order_by(rule.id).offset(skip).limit(limit)
    rules = list(db.scalars(query))
    # A second query for the whole page instead of one per rule (ADR-041).
    latest = latest_executions_of_rules(db, (item.id for item in rules))
    return [schemas.ValidationRuleListItem.from_rule(item, latest.get(item.id)) for item in rules]


@router.get("/rules/{rule_id}", response_model=schemas.ValidationRuleResponse, tags=["Rules"])
def read_rule(rule_id: int, db: Session = Depends(get_db)):
    """Zwraca szczegóły reguły."""
    return get_rule_or_404(db, rule_id)


@router.patch(
    "/rules/{rule_id}",
    response_model=schemas.ValidationRuleResponse,
    tags=["Rules"],
    dependencies=[rule_editors],
)
def update_rule(rule_id: int, changes: schemas.ValidationRuleUpdate, db: Session = Depends(get_db)):
    """Zmienia ustawienia reguły: nazwę, opis, wymiar, próg, wagę, harmonogram i aktywność."""
    db_rule = get_rule_or_404(db, rule_id)
    schedule_before = (db_rule.interval_minutes, db_rule.is_active)
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(db_rule, field, value)
    # A changed interval or a reactivation restarts the schedule from the next dispatcher tick.
    if (db_rule.interval_minutes, db_rule.is_active) != schedule_before:
        db_rule.next_run_at = first_run_at(db_rule)
    db.commit()
    db.refresh(db_rule)
    return db_rule


@router.delete("/rules/{rule_id}", tags=["Rules"], dependencies=[rule_editors])
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    """Usuwa regułę sprawdzającą i historię jej wykonań."""
    db_rule = get_rule_or_404(db, rule_id)
    db.delete(db_rule)
    db.commit()
    return {"status": "success", "message": f"Reguła {rule_id} usunięta"}


@router.post("/rules/{rule_id}/execute", tags=["Execution & History"], dependencies=[rule_editors])
def run_rule_now(rule_id: int, db: Session = Depends(get_db)):
    """Zleca natychmiastowe wykonanie reguły walidacyjnej w tle przez Celery."""
    get_rule_or_404(db, rule_id)
    try:
        task = publish_from_request(
            execute_validation_rule, rule_id, models.ExecutionTrigger.MANUAL.value
        )
    except QueueUnavailableError as error:
        raise HTTPException(status_code=503, detail=QUEUE_UNAVAILABLE_MESSAGE) from error
    return {
        "status": "queued",
        "message": f"Reguła {rule_id} została przekazana do wykonania w tle.",
        "task_id": task.id,
    }


@router.get(
    "/rules/{rule_id}/history",
    response_model=list[schemas.RuleExecutionHistoryResponse],
    tags=["Execution & History"],
)
def get_rule_history(
    rule_id: int,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    date_from: datetime | None = Query(None, alias="from"),
    date_to: datetime | None = Query(None, alias="to"),
    db: Session = Depends(get_db),
):
    """Zwraca historię wykonań dla konkretnej reguły (od najnowszych)."""
    get_rule_or_404(db, rule_id)
    history = models.RuleExecutionHistory
    query = (
        select(history)
        .where(
            history.rule_id == rule_id,
            *time_range_filters(history.execution_time, date_from, date_to),
        )
        .order_by(history.execution_time.desc(), history.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(query))
