from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from celery_worker import (
    QUEUE_UNAVAILABLE_MESSAGE,
    QueueUnavailableError,
    profile_source_table,
    publish_from_request,
)
from database import get_db
from dependencies import connected_source, get_connection_or_404, rule_editors
from introspection import IdentifierError, TableName, verify_profiling_target

# Results contain actual source values (min, max, most frequent values), so reading them
# needs the same roles as the source schema (ADR-037, ADR-038).
router = APIRouter(dependencies=[rule_editors])


@router.post(
    "/connections/{connection_id}/profiling",
    response_model=schemas.ProfilingQueuedResponse,
    tags=["Profiling"],
)
def request_profiling(
    connection_id: int, request: schemas.ProfilingRequest, db: Session = Depends(get_db)
):
    """Zleca profilowanie tabeli (lub jednej kolumny) w tle przez Celery."""
    db_connection = get_connection_or_404(db, connection_id)
    # Verified before queuing, so a typo is reported at once and not as a silent failed task.
    with connected_source(db_connection) as source:
        try:
            target = verify_profiling_target(source, request.table, request.column)
        except IdentifierError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    qualified = f"{target.schema}.{target.name}"
    try:
        task = publish_from_request(profile_source_table, connection_id, qualified, request.column)
    except QueueUnavailableError as error:
        raise HTTPException(status_code=503, detail=QUEUE_UNAVAILABLE_MESSAGE) from error
    return schemas.ProfilingQueuedResponse(
        task_id=task.id, target_table=qualified, target_column=request.column
    )


@router.get(
    "/connections/{connection_id}/profiling",
    response_model=list[schemas.ProfilingResultResponse],
    tags=["Profiling"],
)
def read_profiling(
    connection_id: int,
    table: str | None = Query(
        None, description="Tabela; nazwa bez schematu oznacza schemat public"
    ),
    column: str | None = None,
    db: Session = Depends(get_db),
):
    """Zwraca ostatni wynik profilowania każdej kolumny, w kolejności tabel i kolumn źródła."""
    get_connection_or_404(db, connection_id)
    result = models.ProfilingResult
    filters = [result.database_id == connection_id]
    if table is not None:
        filters.append(result.target_table == TableName.parse(table).qualified)
    if column is not None:
        filters.append(result.target_column == column)
    latest = db.scalars(
        select(result)
        .where(*filters)
        .distinct(result.target_table, result.target_column)
        .order_by(
            result.target_table,
            result.target_column,
            result.profiled_at.desc(),
            result.id.desc(),
        )
    ).all()
    # Ids follow the source column order within a run, which reads better than alphabetical.
    return sorted(latest, key=lambda item: (item.target_table, item.id))
