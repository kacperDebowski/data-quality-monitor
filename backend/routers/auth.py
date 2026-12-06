from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user
from security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
    verify_password_of_unknown_user,
)

router = APIRouter()


@router.post("/auth/login", response_model=schemas.TokenResponse, tags=["Auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Loguje użytkownika (pole username to adres e-mail) i zwraca token JWT."""
    email = form.username.strip().lower()
    user = db.scalar(select(models.User).where(models.User.email == email))
    if user is None:
        verify_password_of_unknown_user(form.password)
    # One message for every failure, so the response does not reveal which accounts exist.
    if user is None or not verify_password(user.password_hash, form.password) or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Nieprawidłowy e-mail lub hasło.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(form.password)
        db.commit()
    return schemas.TokenResponse(access_token=create_access_token(user.id))


@router.get("/auth/me", response_model=schemas.UserResponse, tags=["Auth"])
def read_current_user(user: models.User = Depends(get_current_user)):
    """Zwraca dane zalogowanego użytkownika."""
    return user
