"""Prices come from Kite by themselves: downloaded on first use, kept, and kept up to date.

Fake Kite and Redis, real database. "Today" is Wednesday 12 June 2024.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_market, require_kite
from app.core.config import get_settings
from app.data import kite_session
from app.data.calendar import IST
from app.data.kite_session import redis_store
from app.data.market import Market, MarketDataError, last_settled
from app.data.models import CorporateActionRow, Ohlcv, PriceCoverage
from app.data.repository import load_bars, replace_actions, upsert_bars, upsert_instrument
from app.data.types import CorporateAction, InstrumentInfo
from app.main import app
from app.workers import jobs
from tests.api.conftest import FakeStore, Queue, create_strategy, ema_spec
from tests.data.test_kite import FakeKite, source
from tests.indicators.conftest import synthetic_bars

EVENING = dt.datetime(2024, 6, 12, 18, 0, tzinfo=IST)


class TokenException(Exception):  # noqa: N818 (named like kiteconnect's)
    pass


class PermissionException(Exception):  # noqa: N818
    pass


class World:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.kite, self.store, self.factory = FakeKite(), FakeStore(), factory
        self.now = EVENING
        s = get_settings()
        real_now = dt.datetime.now(dt.UTC)
        kite_session.save(self.store, s, 1, "token", "AB1234", real_now)

    def market(self, user_id: int = 1) -> Market:
        return Market(
            user_id,
            lambda: self.store,
            get_settings(),
            self.factory,
            source_for=lambda s, token: source(self.kite),
            now=lambda: self.now,
        )

    def closes(self, timeframe: str = "1d") -> list[float]:
        with self.factory() as s:
            return list(load_bars(s, "NSE", "RELIANCE", timeframe, adjusted=True)["close"])


@pytest.fixture
def world(factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setattr(get_settings(), "kite_api_key", "k")
    monkeypatch.setattr(get_settings(), "kite_api_secret", SecretStr("shh"))
    w = World(factory)
    w.market().sync_catalog()
    return w


@pytest.fixture
def online(client: TestClient, auth: dict[str, str], world: World) -> dict[str, str]:
    """The API and worker using this fake Kite, with a signed-in user who has connected it."""
    app.dependency_overrides[redis_store] = lambda: world.store
    app.dependency_overrides[get_market] = lambda: world.market()
    del app.dependency_overrides[require_kite]
    return auth


DAY = dt.date(2024, 6, 3)


def test_prices_are_downloaded_once(world: World) -> None:
    world.market().ensure("NSE", "RELIANCE", "1d", DAY, dt.date(2024, 6, 7))
    assert world.kite.calls[0][1].date() == dt.date(2000, 1, 1)  # all the daily history
    assert world.kite.calls[-1][2].date() == dt.date(2024, 6, 12)
    n = len(world.kite.calls)
    world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    assert len(world.kite.calls) == n


def test_new_days_are_added(world: World) -> None:
    world.market().ensure("NSE", "RELIANCE", "5m", DAY)
    before = len(world.closes("5m"))
    world.kite.calls.clear()
    world.now += dt.timedelta(days=1)
    world.market().ensure("NSE", "RELIANCE", "5m", DAY)
    assert len(world.kite.calls) == 1
    assert len(world.closes("5m")) == before + 1


def test_everything_is_replaced_when_kite_rescales_its_history(world: World) -> None:
    world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    before = len(world.closes())
    world.kite.scale = 0.5  # a 1:1 bonus overnight
    world.now += dt.timedelta(days=1)
    world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    assert set(world.closes()) == {50.25} and len(world.closes()) == before + 1


def test_an_earlier_start_downloads_the_longer_range(world: World) -> None:
    world.market().ensure("NSE", "RELIANCE", "5m", DAY)
    world.market().ensure("NSE", "RELIANCE", "5m", dt.date(2024, 5, 1))
    with world.factory() as s:
        cov = s.scalars(select(PriceCoverage).where(PriceCoverage.timeframe == "5m")).one()
        assert (cov.start_date, cov.end_date) == (dt.date(2024, 5, 1), dt.date(2024, 6, 12))


def test_prices_from_other_sources_are_replaced(world: World) -> None:
    with world.factory.begin() as s:
        inst = upsert_instrument(s, InstrumentInfo("NSE", "RELIANCE", "EQ", "Reliance"))
        upsert_bars(s, inst.id, "1d", synthetic_bars(20, seed=1, intraday=False))
        split = CorporateAction(dt.date(2024, 6, 5), "split", ratio_new=2, ratio_old=1)
        replace_actions(s, inst.id, [split], "yahoo")
    world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    assert set(world.closes()) == {100.5}  # Kite's prices are adjusted already: no split again
    with world.factory() as s:
        assert s.scalar(select(func.count()).select_from(CorporateActionRow)) == 0


def test_kites_errors_are_explained(world: World) -> None:
    def failing(exc: Exception) -> Callable[..., Any]:
        def fail(*a: Any) -> Any:
            raise exc

        return fail

    world.kite.historical_data = failing(PermissionException("no"))  # type: ignore[method-assign]
    with pytest.raises(MarketDataError, match="paid Kite Connect plan") as e:
        world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    assert e.value.status == 403
    with world.factory() as s:  # nothing was recorded as downloaded
        assert not s.scalars(select(Ohlcv.ts).join(PriceCoverage, PriceCoverage.instrument_id
            == Ohlcv.instrument_id).where(PriceCoverage.start_date == DAY)).all()  # fmt: skip
    world.kite.historical_data = failing(TokenException("no"))  # type: ignore[method-assign]
    with pytest.raises(MarketDataError, match="Connect again"):
        world.market().ensure("NSE", "RELIANCE", "1d", DAY)
    with pytest.raises(MarketDataError, match="Connect your Zerodha"):  # and it was forgotten
        world.market().ensure("NSE", "RELIANCE", "1d", DAY)


def test_last_settled() -> None:
    assert last_settled(EVENING) == dt.date(2024, 6, 12)
    assert last_settled(EVENING.replace(hour=12)) == dt.date(2024, 6, 11)
    assert last_settled(dt.datetime(2024, 6, 10, 9, 0, tzinfo=IST)) == dt.date(2024, 6, 7)


def test_browse(client: TestClient, online: dict[str, str], world: World) -> None:
    def find(**params: Any) -> list[str]:
        r = client.get("/instruments", params=params, headers=online)
        assert r.status_code == 200, r.text
        return [i["symbol"] for i in r.json()["items"]]

    # TEST and OTHER aren't on Kite's list
    assert find() == ["BAJAJ-AUTO", "NIFTY50", "RELIANCE", "SMALLCO-SM"]
    assert find(q="nifty 50") == find(q="NIFTY50") == find(segment="INDEX") == ["NIFTY50"]
    assert find(q="industries") == ["RELIANCE"]
    assert find(q="%") == []
    assert find(limit=1, offset=1) == ["NIFTY50"]
    assert world.kite.listed == 1  # kept for the day


def test_chart_and_quote(client: TestClient, online: dict[str, str], world: World) -> None:
    world.now = EVENING.replace(hour=11)
    r = client.get("/market/prices", params={"instrument": "NSE:RELIANCE"}, headers=online)
    assert r.status_code == 200, r.text
    last = dt.datetime.fromtimestamp(r.json()["ts"][-1], IST)
    assert last == dt.datetime(2024, 6, 12, 9, 15, tzinfo=IST)  # today's bar is shown ...
    assert len(world.closes()) == len(r.json()["ts"]) - 1  # ... but not stored

    ask = {"instrument": "NSE:NIFTY50"}
    q = client.get("/market/quote", params=ask, headers=online).json()
    assert (q["price"], q["previous_close"], q["market_open"]) == (102.0, 100.0, True)
    assert q["time"] == "2024-06-12T11:00:00+05:30" and q["volume"] is None
    client.get("/market/quote", params=ask, headers=online)
    assert world.kite.quotes == [["NSE:NIFTY 50"]]  # asked once, by Kite's own symbol
    missing = client.get("/market/quote", params={"instrument": "NSE:NOPE"}, headers=online)
    assert missing.status_code == 404


def test_backtest_downloads_what_it_needs(
    client: TestClient,
    online: dict[str, str],
    world: World,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(jobs, "market_for", lambda user_id: world.market(user_id))
    queue.run_now = True
    spec = ema_spec(start_date="2023-01-02", end_date="2023-12-29")
    spec["universe"]["instruments"][0]["symbol"] = "RELIANCE"
    strategy = create_strategy(client, online, spec)
    body = {"strategy_id": strategy["id"], "benchmark": "NSE:NIFTY50"}
    run = client.post("/backtests", json=body, headers=online).json()
    assert run["status"] == "succeeded", run["error"]
    assert {c[0] for c in world.kite.calls} == {738561}  # the index was already covered

    world.store.data.clear()  # the login is gone
    assert client.post("/backtests", json=body, headers=online).status_code == 409


def test_nothing_works_without_kite(
    client: TestClient, online: dict[str, str], world: World
) -> None:
    strategy = create_strategy(client, online)
    world.store.data.clear()
    body = {"strategy_id": strategy["id"]}
    for r in (
        client.get("/instruments", headers=online),
        client.get("/market/prices", params={"instrument": "NSE:RELIANCE"}, headers=online),
        client.get("/market/quote", params={"instrument": "NSE:RELIANCE"}, headers=online),
        client.post("/backtests", json=body, headers=online),
    ):
        assert r.status_code == 409 and "Connect your Zerodha Kite" in r.json()["detail"]
    assert client.get("/instruments").status_code == 401
