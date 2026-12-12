"""API tests run against the ``<db>_test`` database with synthetic market data."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_enqueue, require_kite
from app.core.db import session_factory, set_session_factory
from app.data.kite_session import redis_store
from app.data.market import CATALOG_KEY
from app.data.models import PriceCoverage
from app.data.repository import upsert_bars, upsert_instrument
from app.data.types import InstrumentInfo
from app.main import app
from tests.dbutil import APP_TABLES, DATA_TABLES, test_database_engine, truncate
from tests.indicators.conftest import synthetic_bars

Json = dict[str, Any]


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    engine = test_database_engine()
    yield engine
    engine.dispose()


@pytest.fixture
def factory(db_engine: Engine) -> Iterator[sessionmaker[Session]]:
    truncate(db_engine, f"{APP_TABLES}, {DATA_TABLES}")
    f = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with f.begin() as s:
        for symbol, name, seg, seed in (
            ("TEST", "Test Industries", "EQ", 3),
            ("OTHER", "Other Ltd", "EQ", 4),
            ("NIFTY50", "NIFTY 50", "INDEX", 5),
        ):
            inst = upsert_instrument(s, InstrumentInfo("NSE", symbol, seg, name))  # type: ignore[arg-type]
            upsert_bars(s, inst.id, "1d", synthetic_bars(500, seed=seed, intraday=False))
            # as if just downloaded from Kite, so nothing here needs the network
            inst.kite_token, inst.kite_symbol = seed, name if seg == "INDEX" else symbol
            s.add(
                PriceCoverage(
                    instrument_id=inst.id,
                    timeframe="1d",
                    start_date=dt.date(2000, 1, 1),
                    end_date=dt.date(2099, 1, 1),
                )
            )
    previous = session_factory()
    set_session_factory(f)
    yield f
    set_session_factory(previous)


class Queue:
    """Captures enqueued run ids; ``run_now`` executes them in-process."""

    def __init__(self) -> None:
        self.ids: list[int] = []
        self.run_now = False

    def __call__(self, run_id: int) -> str:
        self.ids.append(run_id)
        if self.run_now:
            from app.workers.jobs import execute_run

            execute_run(run_id)
        return f"task-{run_id}"


@pytest.fixture
def queue() -> Queue:
    return Queue()


class FakeStore:
    """Redis, in memory."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}

    def get(self, name: str) -> Any:
        return self.data.get(name)

    def set(self, name: str, value: str, *, ex: int | None = None) -> Any:
        self.data[name], self.ttl[name] = value, ex

    def delete(self, *names: str) -> Any:
        for n in names:
            self.data.pop(n, None)


@pytest.fixture
def client(factory: sessionmaker[Session], queue: Queue) -> Iterator[TestClient]:
    app.dependency_overrides[get_enqueue] = lambda: queue
    redis = FakeStore()
    redis.set(CATALOG_KEY, "today")
    app.dependency_overrides[redis_store] = lambda: redis
    app.dependency_overrides[require_kite] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def signup(client: TestClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post("/auth/signup", json={"email": email, "password": "correct-horse"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client: TestClient) -> dict[str, str]:
    return signup(client)


def ema_spec(**backtest: Any) -> Json:
    """A daily EMA crossover on NSE:TEST; synthetic data covers 2020-01-01 .. 2021-05-14."""

    def ema(p: int) -> Json:
        return {"type": "indicator", "ind": "EMA", "params": {"period": p}, "source": "close"}

    return {
        "spec_version": "1.0",
        "metadata": {"name": "EMA cross", "version": 1, "description": "test strategy"},
        "universe": {
            "instruments": [{"type": "equity", "exchange": "NSE", "symbol": "TEST"}],
            "segment": "equity_delivery",
        },
        "timeframe": "1d",
        "entry": {
            "long": {"type": "compare", "left": ema(5), "op": "crosses_above", "right": ema(20)}
        },
        "exit": {
            "long": {"type": "compare", "left": ema(5), "op": "crosses_below", "right": ema(20)},
            "stop_loss": {"type": "pct", "percent": 3},
        },
        "sizing": {"type": "percent_equity", "percent": 50},
        "backtest": {
            "start_date": "2020-03-01",
            "end_date": "2021-03-31",
            "initial_capital": 100000,
            "slippage": {"type": "pct", "percent": 0.05},
            "charges_profile": "zerodha_equity_delivery",
            **backtest,
        },
    }


def create_strategy(client: TestClient, auth: dict[str, str], spec: Json | None = None) -> Json:
    r = client.post("/strategies", json={"spec": spec or ema_spec()}, headers=auth)
    assert r.status_code == 201, r.text
    body: Json = r.json()
    return body
