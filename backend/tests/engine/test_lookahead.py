"""Changing a future bar must not change any decision made before it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.engine.models import BacktestResult
from tests.engine.bt_helpers import run, spec
from tests.engine.helpers import Ind, K, P, any_, cmp
from tests.indicators.conftest import synthetic_bars

BARS = synthetic_bars(260, seed=21, intraday=False)

STRATEGY = spec(
    cmp(Ind("EMA", period=5), "crosses_above", Ind("EMA", period=20)),
    exit={
        "long": any_(
            cmp(Ind("RSI", period=7), "gt", K(70)),
            cmp(P(), "crosses_below", Ind("SMA", period=10)),
        ),
        "stop_loss": {"type": "atr", "multiple": 2, "period": 14},
        "target": {"type": "risk_reward", "ratio": 2},
        "trailing_stop": {"type": "pct", "percent": 4},
    },
    sizing={"type": "percent_equity", "percent": 50},
)
STRATEGY["backtest"]["start_date"] = str(BARS["ts"].iloc[30].date())


def before(result: BacktestResult, cut: pd.Timestamp) -> dict[str, Any]:
    eq = result.equity_curve
    return {
        "trades": [t for t in result.trades if t.exit_time < cut],
        "entries": [t.entry_time for t in result.trades if t.entry_time < cut],
        "equity": eq[eq["ts"] < cut].to_dict("records"),
        "events": [e for e in result.events if e.ts < cut],
    }


@pytest.mark.parametrize("k", [60, 100, 150, 200, 255])
@pytest.mark.parametrize("change", ["crash", "spike", "flat"])
def test_future_bar_changes_do_not_affect_the_past(k: int, change: str) -> None:
    base = run(STRATEGY, BARS)
    assert len(base.trades) >= 3, "the scenario should trade"
    altered = BARS.copy()
    factor = {"crash": 0.5, "spike": 2.0, "flat": 1.0}[change]
    cols = ["open", "high", "low", "close"]
    if change == "flat":
        altered.loc[k:, cols] = 100.0
    else:
        altered.loc[k:, cols] = altered.loc[k:, cols] * factor
    cut = BARS["ts"].iloc[k]
    assert before(run(STRATEGY, altered), cut) == before(base, cut)


def test_signal_close_mode_is_also_free_of_look_ahead() -> None:
    k = 120
    altered = BARS.copy()
    altered.loc[k:, ["open", "high", "low", "close"]] *= 0.3
    cut = BARS["ts"].iloc[k]
    a = run(STRATEGY, BARS, fill_mode="signal_close")
    b = run(STRATEGY, altered, fill_mode="signal_close")
    assert before(a, cut) == before(b, cut)


def test_appending_more_data_does_not_change_the_past() -> None:
    short, full = BARS.iloc[:180].reset_index(drop=True), BARS
    cut = BARS["ts"].iloc[179]
    a, b = before(run(STRATEGY, short), cut), before(run(STRATEGY, full), cut)
    assert a["entries"] == b["entries"]
    assert a["events"] == b["events"]


EXAMPLES = sorted((Path(__file__).resolve().parents[3] / "docs" / "examples").glob("*.json"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_run_on_synthetic_data(path: Path) -> None:
    from app.data.types import InstrumentInfo
    from app.engine.backtest import run_backtest
    from app.spec import parse_strategy

    raw = json.loads(path.read_text("utf-8"))
    intraday = raw["timeframe"] != "1d"
    raw["backtest"]["start_date"] = "2024-01-03" if intraday else "2020-03-01"
    raw["backtest"]["end_date"] = "2024-12-31"
    spec_ = parse_strategy(raw)
    data, infos = {}, {}
    for i, inst in enumerate(spec_.universe.instruments):
        key = f"{inst.exchange}:{inst.symbol}"
        data[key] = synthetic_bars(600, seed=i + 1, intraday=intraday)
        infos[key] = InstrumentInfo(inst.exchange, inst.symbol, "EQ")
    result = run_backtest(spec_, data, infos)
    assert result.final_equity > 0
    assert not result.equity_curve.empty
    if spec_.universe.segment == "equity_intraday":
        for t in result.trades:
            assert (
                t.exit_reason != "end_of_data" or t.exit_time == data[t.instrument]["ts"].iloc[-1]
            )
