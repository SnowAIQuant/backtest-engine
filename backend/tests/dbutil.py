"""A migrated ``<db>_test`` database for integration tests (skips if Postgres is down)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from alembic import command
from app.core.config import get_settings

BACKEND = Path(__file__).resolve().parents[1]

APP_TABLES = (
    "kite_accounts, optimisation_trials, optimisations, ai_requests, backtest_results, "
    "backtest_runs, strategy_versions, strategies, users"
)
DATA_TABLES = "price_coverage, corporate_actions, ohlcv, instruments"


def test_database_engine() -> Engine:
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
    return create_engine(test_url)


def truncate(engine: Engine, tables: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


test_database_engine.__test__ = False  # type: ignore[attr-defined]
