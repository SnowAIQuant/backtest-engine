"""Download Kite history in the background with the login the user made in the app.

Progress lives in Redis next to the login. One download runs at a time for the whole server:
Kite's rate limit applies to the API key, not to each user.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import session_factory
from app.data import kite_session
from app.data.calendar import IST
from app.data.ingest import ingest
from app.data.kite_session import Store
from app.data.models import Instrument, Ohlcv
from app.data.sources.base import FetchRequest
from app.data.sources.kite_source import KiteSource

log = logging.getLogger(__name__)

LOCK = "kite:download:lock"
TIME_LIMIT = 3600  # seconds; the lock expires soon after, so a killed worker can't block for ever
KEEP = 7 * 24 * 3600

KiteEnqueue = Callable[[int, list[str], str, str], str | None]


def _key(user_id: int) -> str:
    return f"kite:download:{user_id}"


def read_status(store: Store, user_id: int) -> dict[str, Any] | None:
    raw = store.get(_key(user_id))
    if not raw:
        return None
    status: dict[str, Any] = json.loads(raw)
    if status["status"] in ("queued", "running") and not store.get(LOCK):
        status |= {
            "status": "failed",
            "error": "The download stopped unexpectedly. Start it again.",
        }
    return status


def write_status(store: Store, user_id: int, status: dict[str, Any]) -> None:
    store.set(_key(user_id), json.dumps(status), ex=KEEP)


def begin(store: Store, user_id: int, total: int, timeframe: str) -> bool:
    """Reserve the one download slot; False if a download is already running."""
    if not store.set(LOCK, str(user_id), ex=TIME_LIMIT + 120, nx=True):
        return False
    write_status(
        store,
        user_id,
        {
            "status": "queued",
            "timeframe": timeframe,
            "total": total,
            "current": None,
            "results": [],
            "error": None,
            "finished_at": None,
        },
    )
    return True


def finish(store: Store, user_id: int, status: dict[str, Any], error: str | None) -> None:
    status |= {
        "status": "failed" if error else "succeeded",
        "error": error,
        "current": None,
        "finished_at": dt.datetime.now(dt.UTC).isoformat(),
    }
    write_status(store, user_id, status)
    store.delete(LOCK)


def history_start(
    session: Session, source: KiteSource, symbol: str, tf: str, start: dt.date
) -> dt.date:
    """Go back to the first stored bar if it's earlier than ``start``. Kite rescales old prices
    after rights issues and demergers, so a partial update would leave a jump where it joins."""
    info = source.info(symbol)
    first = session.scalar(
        select(func.min(Ohlcv.ts))
        .join(Instrument, Instrument.id == Ohlcv.instrument_id)
        .where(
            Instrument.exchange == info.exchange,
            Instrument.symbol == info.symbol,
            Ohlcv.timeframe == tf,
        )
    )
    return min(start, first.astimezone(IST).date()) if first else start


def make_source(s: Settings, token: str) -> KiteSource:
    from kiteconnect import KiteConnect

    client = KiteConnect(api_key=s.kite_api_key, access_token=token, timeout=30)
    return KiteSource(client, requests_per_second=s.kite_requests_per_second)


def run_download(
    user_id: int,
    symbols: list[str],
    timeframe: str,
    start: str,
    *,
    store: Store | None = None,
    source_for: Callable[[Settings, str], KiteSource] = make_source,
    factory: sessionmaker[Session] | None = None,
) -> str:
    """Download each symbol; one that fails is reported and the rest continue. Never raises."""
    store, s, factory = (
        store or kite_session.redis_store(),
        get_settings(),
        factory or session_factory(),
    )
    status = read_status(store, user_id) or {"total": len(symbols), "timeframe": timeframe}
    status |= {"status": "running", "results": []}
    error: str | None = None
    try:
        login = kite_session.load(store, s, user_id)
        if login is None:
            error = "The Kite login has expired. Connect again."
            return "failed"
        source = source_for(s, login.access_token)
        for symbol in symbols:
            status["current"] = symbol
            write_status(store, user_id, status)
            try:
                with factory() as session:
                    begin_at = history_start(
                        session, source, symbol, timeframe, dt.date.fromisoformat(start)
                    )
                result = ingest(source, FetchRequest(symbol, timeframe, begin_at), factory)  # type: ignore[arg-type]
                row = {"symbol": symbol, "bars": len(result.bars), "error": None}
            except (ValueError, LookupError) as exc:
                row = {"symbol": symbol, "bars": 0, "error": str(exc.args[0] if exc.args else exc)}
            status["results"].append(row)
        if status["results"] and all(r["error"] for r in status["results"]):
            error = "Nothing could be downloaded."
    except Exception as exc:
        name = type(exc).__name__
        log.warning("kite download failed: %s", name)
        if name == "TokenException":  # logged in elsewhere, or the token was reset
            kite_session.forget(store, user_id)
            error = "Kite ended the login. Connect again."
        elif name == "PermissionException":
            error = f"Your Kite plan doesn't allow this: {exc}"
        else:
            error = f"The download stopped: {name}: {exc}"
    finally:
        finish(store, user_id, status, error)
    return "failed" if error else "succeeded"
