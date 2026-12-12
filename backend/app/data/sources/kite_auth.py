"""Kite Connect credentials: the API key/secret come from settings; the daily access token is
kept in a local, git-ignored file (``KITE_TOKEN_FILE``) written by ``app.data.kite_login``.

Kite access tokens are invalidated every morning around 06:00 IST, and Zerodha requires the
login to be done by a person in a browser, so the token is renewed with the login helper.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.data.calendar import IST

EXPIRY = dt.time(6, 0)  # tokens are flushed around 06:00 IST


class KiteAuthError(RuntimeError):
    """No usable Kite credentials; the message says what to do."""


def token_path(settings: Settings | None = None) -> Path:
    return Path((settings or get_settings()).kite_token_file)


def last_expiry(now: dt.datetime) -> dt.datetime:
    """The most recent 06:00 IST at or before ``now``."""
    local = now.astimezone(IST)
    cut = dt.datetime.combine(local.date(), EXPIRY, tzinfo=IST)
    return cut if local >= cut else cut - dt.timedelta(days=1)


def save_token(access_token: str, user_id: str, path: Path, now: dt.datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"access_token": access_token, "user_id": user_id, "obtained_at": now.isoformat()}
    path.write_text(json.dumps(data))
    os.chmod(path, 0o600)


def load_token(path: Path, now: dt.datetime) -> str:
    if not path.exists():
        raise KiteAuthError(f"no Kite session ({path}); run: python -m app.data.kite_login")
    data = json.loads(path.read_text())
    obtained = dt.datetime.fromisoformat(data["obtained_at"])
    if obtained < last_expiry(now):
        raise KiteAuthError(
            "the Kite session has expired (tokens reset daily at 06:00 IST); "
            "run: python -m app.data.kite_login"
        )
    return str(data["access_token"])


def require_key(settings: Settings) -> str:
    if not settings.kite_api_key:
        raise KiteAuthError("KITE_API_KEY is not set (see .env.example)")
    return settings.kite_api_key


def kite_client(settings: Settings | None = None) -> Any:
    """A logged-in ``KiteConnect`` client for command-line tools: the token file if there is a
    current one, else a login made in the app."""
    s = settings or get_settings()
    from kiteconnect import KiteConnect  # optional dependency: uv sync --extra kite

    from app.data.kite_session import any_login

    key = require_key(s)
    try:
        token = load_token(token_path(s), dt.datetime.now(dt.UTC))
    except KiteAuthError:
        login = any_login(s)
        if login is None:
            raise KiteAuthError(
                "not logged in to Kite: connect in the app (Settings > Zerodha Kite) "
                "or run: python -m app.data.kite_login"
            ) from None
        token = login.access_token
    kite = KiteConnect(api_key=key)
    kite.set_access_token(token)
    return kite
