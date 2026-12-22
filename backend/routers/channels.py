from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from config import get_settings
from crypto import decrypt_text, encrypt_text
from database import get_db
from dependencies import admin_only, get_connection_or_404
from webhooks import (
    WebhookResolveError,
    WebhookUrlError,
    build_test_payload,
    encode_payload,
    send_webhook,
    validate_webhook_url,
)

# Target addresses and secrets are managed by administrators only (ADR-046).
router = APIRouter(dependencies=[admin_only])


def get_channel_or_404(db: Session, channel_id: int) -> models.NotificationChannel:
    channel = db.get(models.NotificationChannel, channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego kanału powiadomień")
    return channel


def check_target(url: str) -> None:
    """SSRF check of a new or changed address (ADR-048); repeated before every send."""
    try:
        validate_webhook_url(url, get_settings().webhook_allow_private_targets)
    except (WebhookUrlError, WebhookResolveError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get(
    "/connections/{connection_id}/channels",
    response_model=list[schemas.NotificationChannelResponse],
    tags=["Notification channels"],
)
def read_channels(connection_id: int, db: Session = Depends(get_db)):
    """Zwraca kanały powiadomień bazy; adres jest zamaskowany, a sekret nigdy nie jest zwracany."""
    get_connection_or_404(db, connection_id)
    channel = models.NotificationChannel
    channels = db.scalars(
        select(channel).where(channel.database_id == connection_id).order_by(channel.id)
    )
    return [schemas.NotificationChannelResponse.from_model(item) for item in channels]


@router.post(
    "/connections/{connection_id}/channels",
    response_model=schemas.NotificationChannelResponse,
    tags=["Notification channels"],
)
def create_channel(
    connection_id: int,
    channel: schemas.NotificationChannelCreate,
    db: Session = Depends(get_db),
):
    """Dodaje kanał webhook dla powiadomień bazy."""
    get_connection_or_404(db, connection_id)
    check_target(channel.url)
    db_channel = models.NotificationChannel(
        database_id=connection_id,
        channel_type=channel.channel_type,
        url_encrypted=encrypt_text(channel.url),
        secret_encrypted=encrypt_text(channel.secret),
        kinds=[kind.value for kind in channel.kinds],
        is_active=channel.is_active,
    )
    db.add(db_channel)
    db.commit()
    db.refresh(db_channel)
    return schemas.NotificationChannelResponse.from_model(db_channel)


@router.patch(
    "/channels/{channel_id}",
    response_model=schemas.NotificationChannelResponse,
    tags=["Notification channels"],
)
def update_channel(
    channel_id: int, changes: schemas.NotificationChannelUpdate, db: Session = Depends(get_db)
):
    """Zmienia adres, sekret, rodzaje zdarzeń lub aktywność kanału; pusty sekret to brak zmian."""
    db_channel = get_channel_or_404(db, channel_id)
    values = changes.model_dump(exclude_unset=True)
    if "url" in values:
        check_target(values["url"])
        db_channel.url_encrypted = encrypt_text(values["url"])
    if values.get("secret"):
        db_channel.secret_encrypted = encrypt_text(values["secret"])
    if "kinds" in values:
        db_channel.kinds = [kind.value for kind in values["kinds"]]
    if "is_active" in values:
        db_channel.is_active = values["is_active"]
    db.commit()
    db.refresh(db_channel)
    return schemas.NotificationChannelResponse.from_model(db_channel)


@router.delete(
    "/channels/{channel_id}", response_model=schemas.DeleteResponse, tags=["Notification channels"]
)
def delete_channel(channel_id: int, db: Session = Depends(get_db)):
    """Usuwa kanał wraz z historią jego dostaw."""
    db.delete(get_channel_or_404(db, channel_id))
    db.commit()
    return schemas.DeleteResponse(status="success", message=f"Kanał {channel_id} usunięty")


@router.post(
    "/channels/{channel_id}/test",
    response_model=schemas.ChannelTestResponse,
    tags=["Notification channels"],
)
def send_test_message(channel_id: int, db: Session = Depends(get_db)):
    """Wysyła podpisaną wiadomość testową; błąd odbiorcy to wynik testu, nie błąd API."""
    db_channel = get_channel_or_404(db, channel_id)
    settings = get_settings()
    payload = build_test_payload(db_channel.database, settings.app_base_url, models.utc_now())
    result = send_webhook(
        decrypt_text(db_channel.url_encrypted, "adresu kanału"),
        decrypt_text(db_channel.secret_encrypted, "sekretu kanału"),
        encode_payload(payload),
        {"X-DQM-Event": "test"},
        settings.webhook_allow_private_targets,
    )
    return schemas.ChannelTestResponse(
        channel_id=channel_id,
        ok=result.ok,
        message=result.message,
        status_code=result.status_code,
        duration_ms=result.duration_ms,
    )
