"""Connect the signed-in user's own Zerodha Kite account.

Each user enters the API key and secret of their own Kite app, then logs in on Kite's page. The
browser comes back to ``<web app>/settings/kite`` with a one-time ``request_token``, which that
page posts here. ``state`` is a short-lived signature that ties the round trip to the signed-in
user, so nobody can attach their Kite login to another account.

A Kite account and an API key belong to one user here: a login that would link either to a second
user is refused. Secrets and tokens are never returned or logged.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, StoreDep
from app.api.schemas import (
    KiteKeysIn,
    KiteLoginUrl,
    KiteSessionIn,
    KiteStatusOut,
)
from app.core.config import Settings, get_settings
from app.data import kite_session
from app.data.kite_session import Store
from app.store.models import KiteAccount

log = logging.getLogger(__name__)
router = APIRouter(prefix="/kite", tags=["kite"])

# An audience also stops this token, which travels in a URL, from being accepted as a login token.
STATE_AUDIENCE = "kite-connect"
STATE_MINUTES = 10


def get_kite_client() -> Callable[[str], Any]:
    """Builds a KiteConnect client for an API key (overridden in tests)."""

    def build(api_key: str) -> Any:
        from kiteconnect import KiteConnect

        return KiteConnect(api_key=api_key, timeout=15)

    return build


ClientDep = Annotated[Callable[[str], Any], Depends(get_kite_client)]


def _keys(db: DB, s: Settings, user_id: int) -> tuple[KiteAccount, str] | None:
    """The user's saved keys and readable secret. Saved under another JWT_SECRET, they're lost."""
    account = db.get(KiteAccount, user_id)
    secret = kite_session.unseal(s, account.api_secret) if account else None
    return (account, secret) if account and secret else None


def _require_keys(db: DB, s: Settings, user_id: int) -> tuple[KiteAccount, str]:
    found = _keys(db, s, user_id)
    if found is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Enter your Kite API key and secret first.")
    return found


def _taken(db: DB, user_id: int, condition: ColumnElement[bool]) -> bool:
    linked = select(KiteAccount.user_id).where(
        KiteAccount.user_id != user_id, KiteAccount.kite_user.is_not(None), condition
    )
    return db.scalar(linked) is not None


KEY_TAKEN = "This Kite API key is already linked to another email. Use your own Kite keys."
ACCOUNT_TAKEN = (
    "This Kite account is already linked to another email. Sign in with that email, or remove "
    "Kite from it in Settings first."
)


def make_state(s: Settings, user_id: int) -> str:
    expires = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=STATE_MINUTES)
    claims = {"sub": str(user_id), "aud": STATE_AUDIENCE, "exp": expires}
    return jwt.encode(claims, s.jwt_secret, algorithm=s.jwt_algorithm)


def state_matches(s: Settings, state: str, user_id: int) -> bool:
    try:
        claims = jwt.decode(
            state, s.jwt_secret, algorithms=[s.jwt_algorithm], audience=STATE_AUDIENCE
        )
    except jwt.PyJWTError:
        return False
    return bool(claims.get("sub") == str(user_id))


def status_out(db: DB, store: Store, user_id: int) -> KiteStatusOut:
    s = get_settings()
    keys = _keys(db, s, user_id)
    login = kite_session.load(store, s, user_id) if keys else None
    return KiteStatusOut(
        has_keys=keys is not None,
        connected=login is not None,
        kite_user=keys[0].kite_user if keys else None,
        expires_at=login.expires_at if login else None,
    )


def _end_login(store: Store, client: Callable[[str], Any], user_id: int) -> None:
    login = kite_session.load(store, get_settings(), user_id)
    if login:
        _invalidate(client(login.api_key), login.access_token)
    kite_session.forget(store, user_id)


def _invalidate(kite: Any, token: str) -> None:
    try:
        kite.invalidate_access_token(token)
    except Exception as exc:  # it's forgotten here either way
        log.warning("kite logout failed: %s", type(exc).__name__)


@router.get("/status")
def kite_status(user: CurrentUser, db: DB, store: StoreDep) -> KiteStatusOut:
    return status_out(db, store, user.id)


@router.put("/keys")
def save_keys(
    body: KiteKeysIn, user: CurrentUser, db: DB, store: StoreDep, client: ClientDep
) -> KiteStatusOut:
    """Save the user's own API key and secret. 409 if the key is linked to another user."""
    if _taken(db, user.id, KiteAccount.api_key == body.api_key):
        raise HTTPException(status.HTTP_409_CONFLICT, KEY_TAKEN)
    _end_login(store, client, user.id)
    account = db.get(KiteAccount, user.id) or KiteAccount(user_id=user.id)
    if account.api_key != body.api_key:
        account.kite_user = None  # linked again by the next login
    account.api_key = body.api_key
    account.api_secret = kite_session.seal(get_settings(), body.api_secret.get_secret_value())
    db.add(account)
    db.commit()
    return status_out(db, store, user.id)


@router.delete("/keys")
def remove(user: CurrentUser, db: DB, store: StoreDep, client: ClientDep) -> KiteStatusOut:
    """Forget the keys and the link, so the Kite account can be used with another email."""
    _end_login(store, client, user.id)
    account = db.get(KiteAccount, user.id)
    if account:
        db.delete(account)
        db.commit()
    return status_out(db, store, user.id)


@router.post("/login-url")
def login_url(user: CurrentUser, db: DB, client: ClientDep) -> KiteLoginUrl:
    s = get_settings()
    account, _ = _require_keys(db, s, user.id)
    back = urlencode({"state": make_state(s, user.id)})
    url = client(account.api_key).login_url()
    return KiteLoginUrl(url=f"{url}&{urlencode({'redirect_params': back})}")


@router.post("/session")
def connect(
    body: KiteSessionIn, user: CurrentUser, db: DB, store: StoreDep, client: ClientDep
) -> KiteStatusOut:
    """Exchange the one-time ``request_token`` for a login that lasts until about 06:00 IST, and
    link the Kite account to this user. 409 if it is linked to another one."""
    s = get_settings()
    if not state_matches(s, body.state, user.id):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This Kite login wasn't started from your account, or took too long. Try again.",
        )
    account, secret = _require_keys(db, s, user.id)
    api_key = account.api_key
    if _taken(db, user.id, KiteAccount.api_key == api_key):
        raise HTTPException(status.HTTP_409_CONFLICT, KEY_TAKEN)
    kite = client(api_key)
    try:
        data = kite.generate_session(body.request_token, api_secret=secret)
        token, kite_user = data["access_token"], str(data["user_id"])
    except Exception as exc:  # kiteconnect's own exception types, or the network
        log.warning("kite login failed: %s", type(exc).__name__)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Kite didn't accept the login. Check your API secret and try again.",
        ) from exc
    account.kite_user = kite_user
    try:
        db.commit()
    except IntegrityError as exc:  # the database has the last word on one user per Kite account
        db.rollback()
        _invalidate(kite, token)
        raise HTTPException(status.HTTP_409_CONFLICT, ACCOUNT_TAKEN) from exc
    kite_session.save(store, s, user.id, api_key, token, kite_user, dt.datetime.now(dt.UTC))
    return status_out(db, store, user.id)


@router.delete("/session")
def disconnect(user: CurrentUser, db: DB, store: StoreDep, client: ClientDep) -> KiteStatusOut:
    """Log out of Kite. The keys and the link stay."""
    _end_login(store, client, user.id)
    return status_out(db, store, user.id)
