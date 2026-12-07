"""Email + password sign-up and login, returning a JWT bearer token."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.api.schemas import Credentials, TokenOut, UserOut
from app.core.security import create_access_token, hash_password, verify_password
from app.store.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def _token(user: User) -> TokenOut:
    return TokenOut(access_token=create_access_token(user.id), user=UserOut.model_validate(user))


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: Credentials, db: DB) -> TokenOut:
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "an account with this email exists") from None
    db.refresh(user)
    return _token(user)


@router.post("/login")
def login(body: Credentials, db: DB) -> TokenOut:
    user = db.scalars(select(User).where(User.email == body.email.lower())).one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email or password")
    return _token(user)


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
