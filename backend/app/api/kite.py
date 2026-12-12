"""Connect a Zerodha Kite account from the app.

The browser goes to Kite's login page and comes back to ``<web app>/settings/kite`` with a
one-time ``request_token``, which that page posts here. ``state`` is a short-lived signature that
ties the round trip to the signed-in user, so nobody can attach their Kite login to another
account. Tokens are never returned or logged.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, StoreDep
from app.api.schemas import (
    KiteLoginUrl,
    KiteSessionIn,
    KiteStatusOut,
)
from app.core.config import Settings, get_settings
from app.data import kite_session
from app.data.kite_session import Store

log = logging.getLogger(__name__)
router = APIRouter(prefix="/kite", tags=["kite"])

# An audience also stops this token, which travels in a URL, from being accepted as a login token.
STATE_AUDIENCE = "kite-connect"
STATE_MINUTES = 10


def get_kite_client() -> Callable[[Settings], Any]:
    """Builds a KiteConnect client (overridden in tests)."""

    def build(s: Settings) -> Any:
        from kiteconnect import KiteConnect

        return KiteConnect(api_key=s.kite_api_key, timeout=15)

    return build


ClientDep = Annotated[Callable[[Settings], Any], Depends(get_kite_client)]


def _settings() -> Settings:
    s = get_settings()
    if not kite_session.configured(s):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Kite isn't set up on this server: set KITE_API_KEY and KITE_API_SECRET.",
        )
    return s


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


def status_out(store: Store, user_id: int) -> KiteStatusOut:
    s = get_settings()
    login = kite_session.load(store, s, user_id)
    return KiteStatusOut(
        configured=kite_session.configured(s),
        connected=login is not None,
        kite_user=login.kite_user if login else None,
        expires_at=login.expires_at if login else None,
    )


@router.get("/status")
def kite_status(user: CurrentUser, store: StoreDep) -> KiteStatusOut:
    return status_out(store, user.id)


@router.post("/login-url")
def login_url(user: CurrentUser, client: ClientDep) -> KiteLoginUrl:
    s = _settings()
    back = urlencode({"state": make_state(s, user.id)})
    return KiteLoginUrl(url=f"{client(s).login_url()}&{urlencode({'redirect_params': back})}")


@router.post("/session")
def connect(
    body: KiteSessionIn, user: CurrentUser, store: StoreDep, client: ClientDep
) -> KiteStatusOut:
    """Exchange the one-time ``request_token`` for a login that lasts until about 06:00 IST."""
    s = _settings()
    if not state_matches(s, body.state, user.id):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This Kite login wasn't started from your account, or took too long. Try again.",
        )
    assert s.kite_api_secret is not None
    try:
        data = client(s).generate_session(
            body.request_token, api_secret=s.kite_api_secret.get_secret_value()
        )
    except Exception as exc:  # kiteconnect's own exception types, or the network
        log.warning("kite login failed: %s", type(exc).__name__)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Kite didn't accept the login. Try connecting again."
        ) from exc
    kite_session.save(
        store, s, user.id, data["access_token"], data.get("user_id", ""), dt.datetime.now(dt.UTC)
    )
    return status_out(store, user.id)


@router.delete("/session")
def disconnect(user: CurrentUser, store: StoreDep, client: ClientDep) -> KiteStatusOut:
    s = get_settings()
    login = kite_session.load(store, s, user.id)
    if login:
        try:
            client(s).invalidate_access_token(login.access_token)
        except Exception as exc:  # it's forgotten here either way
            log.warning("kite logout failed: %s", type(exc).__name__)
    kite_session.forget(store, user.id)
    return status_out(store, user.id)
