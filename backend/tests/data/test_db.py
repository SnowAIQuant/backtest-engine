"""Integration tests against a real TimescaleDB, in a separate ``<db>_test`` database.

Skipped when Postgres is unreachable. Run ``docker compose up -d db`` first.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import get_settings
from app.data.ingest import ingest
from app.data.models import Ohlcv
from app.data.report import build_reports
from app.data.repository import (
    load_actions,
    load_bars,
    replace_actions,
    stored_timeframes,
    upsert_bars,
    upsert_instrument,
)
from app.data.sources.base import FetchRequest
from app.data.sources.csv_source import CsvSource
from app.data.types import CorporateAction, InstrumentInfo
from tests.data.conftest import FIXTURES, flat_bars, ist

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = make_url(get_settings().database_url)
    test_url = url.set(database=f"{url.database}_test")
    try:
        admin = create_engine(url, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": test_url.database}
            )
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
        admin.dispose()
    except OperationalError as exc:
        pytest.skip(f"Postgres not reachable: {exc.orig}")
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option(
        "sqlalchemy.url", test_url.render_as_string(hide_password=False).replace("%", "%%")
    )
    command.upgrade(cfg, "head")
    eng = create_engine(test_url)
    yield eng
    eng.dispose()


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE corporate_actions, ohlcv, instruments RESTART IDENTITY CASCADE")
        )
    return sessionmaker(bind=engine, autoflush=False)


def test_ohlcv_is_a_hypertable(engine: Engine) -> None:
    with engine.connect() as conn:
        found = conn.scalar(
            text(
                "SELECT count(*) FROM timescaledb_information.hypertables "
                "WHERE hypertable_name = 'ohlcv'"
            )
        )
    assert found == 1


def test_ingest_csv_and_load_back(factory: sessionmaker[Session]) -> None:
    src = CsvSource(FIXTURES / "sbin_daily.csv")
    ingest(src, FetchRequest("SBIN", "1d", dt.date(2024, 1, 1)), factory)
    ingest(src, FetchRequest("SBIN", "1d", dt.date(2024, 1, 1)), factory)  # idempotent
    with factory() as s:
        bars = load_bars(s, "NSE", "SBIN", "1d")
        assert len(bars) == 5
        assert bars["ts"].iloc[0] == ist("2024-03-20 09:15")
        assert str(bars["ts"].dt.tz) == "UTC"
        assert bars["close"].iloc[-1] == 768.9
        window = load_bars(
            s, "NSE", "SBIN", "1d", start=ist("2024-03-21 00:00"), end=ist("2024-03-26 00:00")
        )
        assert len(window) == 2


def test_adjusted_bars_served_on_request(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        inst = upsert_instrument(s, InstrumentInfo("NSE", "TEST", "EQ"))
        upsert_bars(s, inst.id, "1d", flat_bars("2024-03-20 09:15", 1, 5, price=200))
        later = flat_bars("2024-03-21 09:15", 1, 5, price=100)
        upsert_bars(s, inst.id, "1d", later)
        replace_actions(
            s, inst.id, [CorporateAction(dt.date(2024, 3, 21), "bonus", 1, 1)], source="test"
        )
    with factory() as s:
        raw = load_bars(s, "NSE", "TEST", "1d")
        adj = load_bars(s, "NSE", "TEST", "1d", adjusted=True)
        assert raw["close"].tolist() == [200.5, 100.5]
        assert adj["close"].tolist() == [100.25, 100.5]
        assert [a.kind for a in load_actions(s, 1)] == ["bonus"]


def test_higher_timeframe_built_from_stored_lower(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        inst = upsert_instrument(s, InstrumentInfo("NSE", "TEST", "EQ"))
        upsert_bars(s, inst.id, "5m", flat_bars("2024-03-26 09:15", 75, 5))
    with factory() as s:
        assert stored_timeframes(s, 1) == ["5m"]
        hourly = load_bars(s, "NSE", "TEST", "1h")
        assert len(hourly) == 7
        with pytest.raises(LookupError, match="no 1m bars"):
            load_bars(s, "NSE", "TEST", "1m")


def test_database_rejects_bad_bars(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        inst_id = upsert_instrument(s, InstrumentInfo("NSE", "TEST", "EQ")).id
    with pytest.raises(IntegrityError), factory.begin() as s:
        s.add(
            Ohlcv(
                instrument_id=inst_id,
                timeframe="1d",
                ts=ist("2024-03-26 09:15"),
                open=10,
                high=9,
                low=11,
                close=10,
                volume=1,
            )
        )


def test_report_over_stored_data(factory: sessionmaker[Session]) -> None:
    ingest(
        CsvSource(FIXTURES / "sbin_daily.csv"),
        FetchRequest("SBIN", "1d", dt.date(2024, 1, 1)),
        factory,
    )
    reports = build_reports("NSE", None, None, factory)
    assert len(reports) == 1 and reports[0].ok
    assert "NSE:SBIN 1d: 5 bars" in reports[0].render()
