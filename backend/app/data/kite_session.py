"""Kite logins made from the app, one per user.

Kept in Redis, not the database: a login is only good until about 06:00 IST, and Redis deletes
it then. Tokens and API secrets are encrypted with a key made from JWT_SECRET, because a Kite
token can also place orders; this app never does.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.data.sources.kite_auth import last_expiry


class Store(Protocol):
    """The few Redis commands used here (a dict-backed fake in tests)."""

    def get(self, name: str) -> Any: ...
    def set(self, name: str, value: str, *, ex: int | None = None) -> Any: ...
    def delete(self, *names: str) -> Any: ...


@lru_cache
def redis_store() -> Store:
    import redis

    store: Store = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    return store


@dataclass(frozen=True)
class KiteSession:
    api_key: str
    access_token: str
    kite_user: str
    expires_at: dt.datetime


def _cipher(s: Settings) -> Any:
    from cryptography.fernet import Fernet

    secret = f"kite:{s.jwt_secret}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def seal(s: Settings, text: str) -> str:
    sealed: bytes = _cipher(s).encrypt(text.encode())
    return sealed.decode()


def unseal(s: Settings, sealed: str) -> str | None:
    """None if it was sealed under another JWT_SECRET."""
    from cryptography.fernet import InvalidToken

    try:
        text: bytes = _cipher(s).decrypt(sealed.encode())
    except InvalidToken:
        return None
    return text.decode()


def _key(user_id: int) -> str:
    return f"kite:session:{user_id}"


def save(
    store: Store,
    s: Settings,
    user_id: int,
    api_key: str,
    token: str,
    kite_user: str,
    now: dt.datetime,
) -> KiteSession:
    expires = last_expiry(now) + dt.timedelta(days=1)
    data = {
        "api_key": api_key,
        "token": token,
        "kite_user": kite_user,
        "expires_at": expires.isoformat(),
    }
    seconds = max(1, int((expires - now).total_seconds()))
    store.set(_key(user_id), seal(s, json.dumps(data)), ex=seconds)
    return KiteSession(api_key, token, kite_user, expires)


def load(store: Store, s: Settings, user_id: int) -> KiteSession | None:
    """The user's login, or None if there is none, it has expired, or JWT_SECRET has changed."""
    raw = store.get(_key(user_id))
    text = unseal(s, raw) if raw else None
    if text is None:
        return None
    data = json.loads(text)
    expires = dt.datetime.fromisoformat(data["expires_at"])
    if expires <= dt.datetime.now(dt.UTC):
        return None
    return KiteSession(data["api_key"], data["token"], data["kite_user"], expires)


def forget(store: Store, user_id: int) -> None:
    store.delete(_key(user_id))


def any_login(s: Settings) -> KiteSession | None:
    """Some login made in the app, for command-line tools run on the server."""
    import redis

    store = redis.Redis.from_url(s.redis_url, decode_responses=True)
    for key in store.scan_iter("kite:session:*"):
        found = load(store, s, int(str(key).rsplit(":", 1)[1]))
        if found:
            return found
    return None
