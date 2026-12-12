"""Kite logins made from the app, one per user.

Kept in Redis, not the database: a login is only good until about 06:00 IST, and Redis deletes
it then. The token is encrypted (the key needs KITE_API_SECRET), because a Kite token can also
place orders; this app never does.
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
    def set(self, name: str, value: str, *, ex: int | None = None, nx: bool = False) -> Any: ...
    def delete(self, *names: str) -> Any: ...


@lru_cache
def redis_store() -> Store:
    import redis

    store: Store = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    return store


@dataclass(frozen=True)
class KiteSession:
    access_token: str
    kite_user: str
    expires_at: dt.datetime


def configured(s: Settings) -> bool:
    return bool(s.kite_api_key and s.kite_api_secret and s.kite_api_secret.get_secret_value())


def _cipher(s: Settings) -> Any:
    from cryptography.fernet import Fernet

    if s.kite_api_secret is None:
        raise RuntimeError("KITE_API_SECRET is not set")
    secret = f"kite-session:{s.jwt_secret}:{s.kite_api_secret.get_secret_value()}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _key(user_id: int) -> str:
    return f"kite:session:{user_id}"


def save(
    store: Store, s: Settings, user_id: int, token: str, kite_user: str, now: dt.datetime
) -> KiteSession:
    expires = last_expiry(now) + dt.timedelta(days=1)
    data = json.dumps({"token": token, "kite_user": kite_user, "expires_at": expires.isoformat()})
    seconds = max(1, int((expires - now).total_seconds()))
    store.set(_key(user_id), _cipher(s).encrypt(data.encode()).decode(), ex=seconds)
    return KiteSession(token, kite_user, expires)


def load(store: Store, s: Settings, user_id: int) -> KiteSession | None:
    """The user's login, or None if there is none, it has expired, or the keys have changed."""
    from cryptography.fernet import InvalidToken

    raw = store.get(_key(user_id)) if configured(s) else None
    if not raw:
        return None
    try:
        data = json.loads(_cipher(s).decrypt(raw.encode()))
    except InvalidToken:
        return None
    expires = dt.datetime.fromisoformat(data["expires_at"])
    if expires <= dt.datetime.now(dt.UTC):
        return None
    return KiteSession(data["token"], data["kite_user"], expires)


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
