from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from celery_worker import queue_delivery
from database import get_db
from dependencies import get_current_user, rule_editors

router = APIRouter(dependencies=[Depends(get_current_user)])

QUEUE_UNAVAILABLE_MESSAGE = (
    "Nie udało się zakolejkować wysyłki. Dostawa pozostaje nieudana; spróbuj ponownie za chwilę."
)


def delivery_response(
    delivery: models.NotificationDelivery, label: str
) -> schemas.NotificationDeliveryResponse:
    return schemas.NotificationDeliveryResponse(
        id=delivery.id,
        channel_id=delivery.channel_id,
        channel_label=label,
        status=delivery.status,
        attempts=delivery.attempts,
        last_attempt_at=delivery.last_attempt_at,
        error_message=delivery.error_message,
    )


def notification_responses(
    db: Session, notifications: list[models.Notification]
) -> list[schemas.NotificationResponse]:
    """Adds the deliveries of all notifications with one extra query instead of one each."""
    ids = [notification.id for notification in notifications]
    by_notification: dict[int, list[schemas.NotificationDeliveryResponse]] = {}
    if ids:
        rows = db.execute(
            select(models.NotificationDelivery, models.NotificationChannel)
            .join(models.NotificationChannel)
            .where(models.NotificationDelivery.notification_id.in_(ids))
            .order_by(models.NotificationDelivery.id)
        ).all()
        labels: dict[int, str] = {}
        for delivery, channel in rows:
            if channel.id not in labels:
                labels[channel.id] = schemas.channel_label(channel)
            by_notification.setdefault(delivery.notification_id, []).append(
                delivery_response(delivery, labels[channel.id])
            )
    return [
        schemas.NotificationResponse(
            id=notification.id,
            database_id=notification.database_id,
            rule_id=notification.rule_id,
            kind=notification.kind,
            message=notification.message,
            created_at=notification.created_at,
            acknowledged_at=notification.acknowledged_at,
            deliveries=by_notification.get(notification.id, []),
        )
        for notification in notifications
    ]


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
    return notification_responses(db, list(db.scalars(query)))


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
    return notification_responses(db, [notification])[0]


@router.post(
    "/deliveries/{delivery_id}/retry",
    response_model=schemas.NotificationDeliveryResponse,
    tags=["Notifications"],
    dependencies=[rule_editors],
)
def retry_delivery(delivery_id: int, db: Session = Depends(get_db)):
    """Ponawia nieudaną dostawę webhookiem od pierwszej próby (ADR-046)."""
    delivery = db.get(models.NotificationDelivery, delivery_id)
    if not delivery:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiej dostawy")
    if delivery.status != models.DeliveryStatus.FAILED:
        raise HTTPException(
            status_code=409, detail="Ponowić można tylko dostawę, która się nie powiodła."
        )
    delivery.status = models.DeliveryStatus.PENDING
    delivery.attempts = 0
    delivery.error_message = None
    db.commit()
    db.refresh(delivery)
    # Queued after the commit, so the task sees the PENDING status (ADR-035 pattern).
    if not queue_delivery(db, delivery.id, fail_fast=True):
        raise HTTPException(status_code=503, detail=QUEUE_UNAVAILABLE_MESSAGE)
    return delivery_response(delivery, schemas.channel_label(delivery.channel))
