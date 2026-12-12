"""Market data for the app, always from Zerodha Kite with the signed-in user's login.

Prices are downloaded the first time they are needed (a chart or a backtest) and kept in
``ohlcv``; ``price_coverage`` records which days are stored, so nothing is fetched twice.

They are stored exactly as Kite sends them. Kite rescales its history after splits, bonuses and
similar events, so each update re-reads the last few stored days: if they no longer match, the
whole series is downloaded again. Bars from other sources (the sample data) have no coverage row
and are replaced, with their corporate actions, the first time an instrument is used.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable
from functools import cached_property
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.data import kite_session
from app.data.calendar import IST, SESSION_CLOSE, SESSION_OPEN, nse_calendar
from app.data.ingest import drop_invalid
from app.data.kite_session import KiteSession, Store
from app.data.models import CorporateActionRow, Instrument, Ohlcv, PriceCoverage
from app.data.repository import get_instrument, load_bars, upsert_bars
from app.data.sources.kite_source import KiteSource, is_index
from app.data.types import empty_bars

log = logging.getLogger(__name__)

SETTLED = dt.time(16, 0)  # a day's bars are final after this (IST)
DAILY_FROM = dt.date(2000, 1, 1)  # daily history is small: always keep all of it
OVERLAP_DAYS = 10
CATALOG_KEY = "kite:catalog"
CATALOG_FAILED = "kite:catalog:failed"
CATALOG_TIME = dt.time(8, 30)  # Kite publishes the day's instrument list by then (IST)
LOCK = 7301  # namespace for advisory locks on instruments


class MarketDataError(Exception):
    """Prices can't be had; the message is for the user and ``status`` is the HTTP status."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


CONNECT_FIRST = "Connect your Zerodha Kite account first."


def make_source(s: Settings, login: KiteSession) -> KiteSource:
    from kiteconnect import KiteConnect

    client = KiteConnect(api_key=login.api_key, access_token=login.access_token, timeout=30)
    return KiteSource(client, requests_per_second=s.kite_requests_per_second)


def last_settled(now: dt.datetime) -> dt.date:
    """The latest trading day whose bars are final."""
    local = now.astimezone(IST)
    day = local.date() if local.time() >= SETTLED else local.date() - dt.timedelta(days=1)
    while not nse_calendar().is_trading_day(day):
        day -= dt.timedelta(days=1)
    return day


def market_open(now: dt.datetime) -> bool:
    local = now.astimezone(IST)
    in_session = SESSION_OPEN <= local.time() < SESSION_CLOSE
    return in_session and nse_calendar().is_trading_day(local.date())


class Market:
    def __init__(
        self,
        user_id: int,
        store: Callable[[], Store],
        settings: Settings,
        factory: sessionmaker[Session],
        source_for: Callable[[Settings, KiteSession], KiteSource] = make_source,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ) -> None:
        self.user_id = user_id
        self._store, self._settings, self._factory = store, settings, factory
        self._source_for, self._now = source_for, now

    @cached_property
    def source(self) -> KiteSource:
        login = kite_session.load(self._store(), self._settings, self.user_id)
        if login is None:
            raise MarketDataError(CONNECT_FIRST, 409)
        return self._source_for(self._settings, login)

    def _ask(self, fn: Callable[..., Any], *args: Any) -> Any:
        """Call Kite, turning its errors into messages for the user."""
        try:
            return fn(*args)
        except MarketDataError:
            raise
        except Exception as exc:
            name = type(exc).__name__
            log.warning("kite request failed: %s", name)
            if name == "TokenException":  # logged in elsewhere, or reset
                kite_session.forget(self._store(), self.user_id)
                raise MarketDataError("Kite ended your login. Connect again.", 409) from exc
            if name == "PermissionException":
                raise MarketDataError(
                    "Your Kite Connect app doesn't include market data. Prices need the paid "
                    "Kite Connect plan (developers.kite.trade).",
                    403,
                ) from exc
            raise MarketDataError(f"Kite didn't answer ({name}). Try again.") from exc

    # -------------------------------------------------------------- instrument list

    def sync_catalog(self) -> None:
        """Refresh the list of instruments, at most once a day."""
        store = self._store()
        now = self._now().astimezone(IST)
        due = dt.datetime.combine(now.date(), CATALOG_TIME, tzinfo=IST)
        if due <= now:
            due += dt.timedelta(days=1)
        seconds = max(1, int((due - now).total_seconds()))
        if store.get(CATALOG_KEY):
            return
        if store.get(CATALOG_FAILED):  # don't keep asking while Kite is down
            raise MarketDataError("Kite's stock list isn't available right now. Try again soon.")
        source = self.source
        try:
            rows = self._ask(source.instruments)
        except MarketDataError as exc:
            if exc.status == 502:
                store.set(CATALOG_FAILED, "1", ex=30)
            raise
        values = {
            (r["exchange"], symbol): {
                "exchange": r["exchange"],
                "symbol": symbol,
                "segment": "INDEX" if is_index(r) else "EQ",
                "name": str(r.get("name") or symbol)[:200],
                "tick_size": float(r.get("tick_size") or 0.05),
                "lot_size": int(r.get("lot_size") or 1),
                "kite_token": int(r["instrument_token"]),
                "kite_symbol": r["tradingsymbol"],
            }
            for r in rows
            # "NIFTY 50" is NIFTY50 in specs; a share never has a space
            if len(symbol := str(r["tradingsymbol"]).replace(" ", "")) <= 32
        }
        if not values:
            raise MarketDataError("Kite returned an empty instrument list. Try again.")
        batch = list(values.values())
        with self._factory.begin() as s:
            s.execute(select(func.pg_advisory_xact_lock(LOCK, 0)))
            s.execute(update(Instrument).values(kite_token=None))  # delisted ones stay unset
            for i in range(0, len(batch), 1000):
                stmt = insert(Instrument).values(batch[i : i + 1000])
                s.execute(
                    stmt.on_conflict_do_update(
                        constraint="uq_instruments_exchange_symbol",
                        set_={
                            c: stmt.excluded[c]
                            for c in (
                                "segment",
                                "name",
                                "tick_size",
                                "lot_size",
                                "kite_token",
                                "kite_symbol",
                            )
                        },
                    )
                )
        store.set(CATALOG_KEY, now.isoformat(), ex=seconds)

    # -------------------------------------------------------------- prices

    def ensure(
        self, exchange: str, symbol: str, timeframe: str, start: dt.date, end: dt.date | None = None
    ) -> None:
        """Make sure the bars of start..end (default: the last finished day) are stored."""
        settled = last_settled(self._now())
        need = min(end or settled, settled)
        if timeframe == "1d":
            start = DAILY_FROM
        if start > need:
            return
        with self._factory.begin() as s:
            try:
                inst = get_instrument(s, exchange, symbol)
            except LookupError as exc:
                raise MarketDataError(f"{exchange}:{symbol} isn't on Kite's list.", 404) from exc

            def covered() -> PriceCoverage | None:
                return s.get(PriceCoverage, (inst.id, timeframe), populate_existing=True)

            def enough(c: PriceCoverage | None) -> bool:
                return c is not None and c.start_date <= start and c.end_date >= need

            if enough(covered()):
                return
            # parallel jobs wait here for the first one to download, then find it stored
            s.execute(select(func.pg_advisory_xact_lock(LOCK, inst.id)))
            cov = covered()
            if enough(cov):
                return
            if inst.kite_token is None:
                raise MarketDataError(f"{exchange}:{symbol} is no longer listed on Kite.", 404)
            if cov is None:
                self._drop_other_sources(s, inst.id)
                cov = PriceCoverage(
                    instrument_id=inst.id, timeframe=timeframe, start_date=start, end_date=settled
                )
                s.add(cov)
                self._replace(s, inst, timeframe, start, settled)
            elif start < cov.start_date or not self._append(s, inst, timeframe, cov, settled):
                cov.start_date = min(start, cov.start_date)
                self._replace(s, inst, timeframe, cov.start_date, settled)
            cov.end_date = max(cov.end_date, settled)
            cov.updated_at = self._now()

    def _fetch(
        self, inst: Instrument, timeframe: str, start: dt.date, end: dt.date
    ) -> pd.DataFrame:
        bars = self._ask(self.source.bars, inst.kite_token, timeframe, start, end)
        return drop_invalid(bars)[0]

    @staticmethod
    def _drop_other_sources(s: Session, instrument_id: int) -> None:
        mine = select(PriceCoverage.timeframe).where(PriceCoverage.instrument_id == instrument_id)
        s.execute(
            delete(Ohlcv).where(Ohlcv.instrument_id == instrument_id, Ohlcv.timeframe.not_in(mine))
        )
        s.execute(
            delete(CorporateActionRow).where(CorporateActionRow.instrument_id == instrument_id)
        )

    def _replace(
        self, s: Session, inst: Instrument, timeframe: str, start: dt.date, end: dt.date
    ) -> None:
        bars = self._fetch(inst, timeframe, start, end)
        mine = (Ohlcv.instrument_id == inst.id, Ohlcv.timeframe == timeframe)
        if bars.empty and s.scalar(select(Ohlcv.ts).where(*mine).limit(1)):
            raise MarketDataError(f"Kite returned no prices for {inst.symbol}. Try again.")
        s.execute(delete(Ohlcv).where(*mine))
        upsert_bars(s, inst.id, timeframe, bars)

    def _append(
        self, s: Session, inst: Instrument, timeframe: str, cov: PriceCoverage, end: dt.date
    ) -> bool:
        """Add the newest days. False if the stored ones no longer match Kite's."""
        since = max(cov.start_date, cov.end_date - dt.timedelta(days=OVERLAP_DAYS))
        new = self._fetch(inst, timeframe, since, end)
        old = (
            load_bars(
                s,
                inst.exchange,
                inst.symbol,
                timeframe,
                start=dt.datetime.combine(since, dt.time(), IST),
            )
            if len(new)
            else empty_bars()
        )
        both = old.merge(new, on="ts", suffixes=("_old", "_new"))
        if both.empty or not np.allclose(both["close_old"], both["close_new"], rtol=1e-3):
            return False
        upsert_bars(s, inst.id, timeframe, new)
        return True

    def today(self, inst: Instrument, timeframe: str) -> pd.DataFrame:
        """Today's bars so far, for charts only: never stored, the last one is unfinished."""
        now = self._now().astimezone(IST)
        started = now.time() >= SESSION_OPEN and nse_calendar().is_trading_day(now.date())
        if not started or last_settled(now) >= now.date():
            return empty_bars()
        return self._fetch(inst, timeframe, now.date(), now.date())

    def quote(self, inst: Instrument) -> dict[str, Any]:
        """The latest price. Shared for a second: Kite allows one quote request per second."""
        key = f"kite:quote:{self.user_id}:{inst.id}"
        cached = self._store().get(key)
        if cached:
            found: dict[str, Any] = json.loads(cached)
            return found
        name = f"{inst.exchange}:{inst.kite_symbol or inst.symbol}"
        q = self._ask(self.source.call, self.source.client.quote, [name]).get(name)
        if not q:
            raise MarketDataError(f"Kite has no price for {inst.exchange}:{inst.symbol}.", 404)
        ohlc = q.get("ohlc") or {}
        previous = ohlc.get("close") or None
        at = q.get("last_trade_time") or q.get("timestamp")
        if isinstance(at, dt.datetime) and at.tzinfo is None:
            at = at.replace(tzinfo=IST)
        out = {
            "price": q["last_price"],
            "previous_close": previous,
            "open": ohlc.get("open") or None,
            "high": ohlc.get("high") or None,
            "low": ohlc.get("low") or None,
            "volume": q.get("volume") if inst.segment == "EQ" else None,
            "time": at.isoformat() if isinstance(at, dt.datetime) else None,
            "market_open": market_open(self._now()),
        }
        self._store().set(key, json.dumps(out), ex=1)
        return out
