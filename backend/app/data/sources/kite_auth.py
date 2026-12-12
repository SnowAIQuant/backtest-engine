"""When Kite logins end, and a logged-in client for command-line tools."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.core.config import Settings, get_settings
from app.data.calendar import IST

EXPIRY = dt.time(6, 0)  # Kite ends every login around 06:00 IST


class KiteAuthError(RuntimeError):
    """No usable Kite login; the message says what to do."""


def last_expiry(now: dt.datetime) -> dt.datetime:
    """The most recent 06:00 IST at or before ``now``."""
    local = now.astimezone(IST)
    cut = dt.datetime.combine(local.date(), EXPIRY, tzinfo=IST)
    return cut if local >= cut else cut - dt.timedelta(days=1)


def kite_client(settings: Settings | None = None) -> Any:
    """A ``KiteConnect`` client using a login made in the app."""
    s = settings or get_settings()
    from kiteconnect import KiteConnect

    from app.data.kite_session import any_login

    login = any_login(s)
    if login is None:
        raise KiteAuthError("not logged in to Kite: open the app and connect first")
    return KiteConnect(api_key=s.kite_api_key, access_token=login.access_token)
