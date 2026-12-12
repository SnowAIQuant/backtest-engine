"""Shared FastAPI dependencies."""

from __future__ import annotations

import contextlib
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, session_factory
from app.core.security import decode_access_token
from app.data import kite_session
from app.data.kite_session import Store, redis_store
from app.data.market import CONNECT_FIRST, Market, MarketDataError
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


StoreDep = Annotated[Store, Depends(redis_store)]


def require_kite(user: CurrentUser, store: StoreDep) -> None:
    """Everything that uses prices needs the user's Kite login."""
    if kite_session.load(store, get_settings(), user.id) is None:
        raise MarketDataError(CONNECT_FIRST, 409)


def get_market(user: CurrentUser, store: StoreDep) -> Market:
    return Market(user.id, lambda: store, get_settings(), session_factory())


MarketDep = Annotated[Market, Depends(get_market)]


def fresh_catalog(market: MarketDep) -> None:
    """Refresh the list of instruments specs are checked against, if Kite can be asked now;
    otherwise the last known list is used."""
    with contextlib.suppress(MarketDataError):
        market.sync_catalog()
