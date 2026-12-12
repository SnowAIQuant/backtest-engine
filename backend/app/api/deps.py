"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import decode_access_token
from app.store.models import User
from app.workers.jobs import Enqueue
from app.workers.optimise_jobs import HoldoutEnqueue, OptimiseEnqueue

DB = Annotated[Session, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False)


def current_user(
    db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    user_id = decode_access_token(creds.credentials) if creds else None
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "not signed in, or the session has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def get_enqueue() -> Enqueue:
    """How runs reach the workers (overridden in tests)."""
    from app.workers.tasks import enqueue_backtest

    return enqueue_backtest


EnqueueDep = Annotated[Enqueue, Depends(get_enqueue)]


def get_optimise_enqueue() -> OptimiseEnqueue:
    from app.workers.tasks import enqueue_optimisation

    return enqueue_optimisation


def get_holdout_enqueue() -> HoldoutEnqueue:
    from app.workers.tasks import enqueue_holdout

    return enqueue_holdout


OptimiseEnqueueDep = Annotated[OptimiseEnqueue, Depends(get_optimise_enqueue)]
HoldoutEnqueueDep = Annotated[HoldoutEnqueue, Depends(get_holdout_enqueue)]
