from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import admin_only
from security import hash_password

router = APIRouter(dependencies=[admin_only])


class EmailTakenError(Exception):
    pass


def add_user(db: Session, data: schemas.UserCreate) -> models.User:
    """Shared by the API and create_admin.py."""
    if db.scalar(select(models.User).where(models.User.email == data.email)):
        raise EmailTakenError(f"Użytkownik o adresie {data.email} już istnieje.")
    user = models.User(email=data.email, password_hash=hash_password(data.password), role=data.role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user_or_404(db: Session, user_id: int) -> models.User:
    user = db.get(models.User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego użytkownika")
    return user


def other_active_admins(db: Session, user_id: int) -> int:
    user = models.User
    return db.scalar(
        select(func.count()).where(
            user.role == models.UserRole.ADMIN, user.is_active.is_(True), user.id != user_id
        )
    )


@router.get("/users/", response_model=list[schemas.UserResponse], tags=["Users"])
def read_users(db: Session = Depends(get_db)):
    """Zwraca listę użytkowników (tylko ADMIN)."""
    return list(db.scalars(select(models.User).order_by(models.User.id)))


@router.post("/users/", response_model=schemas.UserResponse, tags=["Users"])
def create_user(data: schemas.UserCreate, db: Session = Depends(get_db)):
    """Tworzy konto użytkownika z rolą (tylko ADMIN)."""
    try:
        return add_user(db, data)
    except EmailTakenError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/users/{user_id}", response_model=schemas.UserResponse, tags=["Users"])
def update_user(user_id: int, changes: schemas.UserUpdate, db: Session = Depends(get_db)):
    """Zmienia rolę, aktywność lub hasło użytkownika (tylko ADMIN)."""
    user = get_user_or_404(db, user_id)
    values = changes.model_dump(exclude_unset=True)
    stays_admin = values.get("role", user.role) == models.UserRole.ADMIN
    stays_active = values.get("is_active", user.is_active)
    # Without an active ADMIN nobody could manage users again except through create_admin.py.
    if (
        user.role == models.UserRole.ADMIN
        and user.is_active
        and not (stays_admin and stays_active)
        and other_active_admins(db, user.id) == 0
    ):
        raise HTTPException(
            status_code=409,
            detail="Nie można odebrać roli ani dezaktywować ostatniego aktywnego administratora.",
        )

    if "password" in values:
        user.password_hash = hash_password(values.pop("password"))
    for field, value in values.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user
