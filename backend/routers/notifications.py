from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, rule_editors

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get(
    "/notifications/", response_model=list[schemas.NotificationResponse], tags=["Notifications"]
)
def read_notifications(
    database_id: int | None = None,
    unread: bool | None = Query(
        None, description="true: tylko niepotwierdzone, false: tylko potwierdzone"
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Zwraca powiadomienia (od najnowszych) z filtrem bazy i stanu potwierdzenia."""
    notification = models.Notification
    filters = []
    if database_id is not None:
        filters.append(notification.database_id == database_id)
    if unread is not None:
        acknowledged = notification.acknowledged_at
        filters.append(acknowledged.is_(None) if unread else acknowledged.is_not(None))
    query = (
        select(notification)
        .where(*filters)
        .order_by(notification.created_at.desc(), notification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(query))


@router.post(
    "/notifications/{notification_id}/ack",
    response_model=schemas.NotificationResponse,
    tags=["Notifications"],
    dependencies=[rule_editors],
)
def acknowledge_notification(notification_id: int, db: Session = Depends(get_db)):
    """Potwierdza powiadomienie; ponowne potwierdzenie zachowuje pierwotny czas."""
    notification = db.get(models.Notification, notification_id)
    if not notification:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego powiadomienia")
    if notification.acknowledged_at is None:
        notification.acknowledged_at = models.utc_now()
        db.commit()
        db.refresh(notification)
    return notification
