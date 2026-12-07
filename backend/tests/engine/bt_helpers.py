"""Hand-made bar data and spec builders for backtest tests."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pandas as pd

from app.data.types import InstrumentInfo
from app.engine.backtest import run_backtest
from app.engine.charges import ChargesProfile
from app.engine.models import BacktestResult, FillMode
from app.spec import parse_strategy
from tests.data.conftest import make_bars
from tests.engine.helpers import K, P, cmp, spec_dict

KEY = "NSE:TEST"
ALWAYS = cmp(P(), "gt", K(0))
NEVER = cmp(P(), "gt", K(1e9))

Row = tuple[float, float, float, float]  # open, high, low, close


def daily(rows: Sequence[Row], start: str = "2024-01-01", volume: float = 1000) -> pd.DataFrame:
    days = pd.bdate_range(start, periods=len(rows))
    return make_bars(
        [
            (f"{d:%Y-%m-%d} 09:15", o, h, l_, c, volume)
            for d, (o, h, l_, c) in zip(days, rows, strict=True)
        ]
    )


def intraday(rows: Sequence[tuple[str, float, float, float, float]]) -> pd.DataFrame:
    """Rows of ('YYYY-MM-DD HH:MM' IST, open, high, low, close)."""
    return make_bars([(t, o, h, l_, c, 1000) for t, o, h, l_, c in rows])


def spec(entry: dict[str, Any] = ALWAYS, **overrides: Any) -> dict[str, Any]:
    s = spec_dict(entry, **overrides)
    s["backtest"]["start_date"] = "2024-01-01"
    return s


def intraday_spec(
    entry: dict[str, Any] = ALWAYS, square_off: str = "15:15", **overrides: Any
) -> dict[str, Any]:
    exit_rules = {"square_off_time": square_off, **overrides.pop("exit", {})}
    s = spec(
        entry,
        timeframe="5m",
        universe={
            "instruments": [{"type": "equity", "exchange": "NSE", "symbol": "TEST"}],
            "segment": "equity_intraday",
        },
        exit=exit_rules,
        **overrides,
    )
    return s


def run(
    spec_json: dict[str, Any],
    bars: pd.DataFrame,
    *,
    lot_size: int = 1,
    tick_size: float = 0.05,
    fill_mode: FillMode = "next_open",
    charges: ChargesProfile | None = None,
) -> BacktestResult:
    info = InstrumentInfo("NSE", "TEST", "EQ", tick_size=tick_size, lot_size=lot_size)
    return run_backtest(
        parse_strategy(spec_json), {KEY: bars}, {KEY: info}, fill_mode=fill_mode, charges=charges
    )


def qty(n: int) -> dict[str, Any]:
    return {"type": "fixed_quantity", "quantity": n}
