"""Metrics on small series worked out by hand."""

from __future__ import annotations

import datetime as dt
import json
import math

import pandas as pd
import pytest

from app.core.config import Settings
from app.engine.models import Side, Trade
from app.metrics import compute_metrics
from app.metrics.benchmark import alpha_beta, benchmark_equity, compare
from app.metrics.drawdown import drawdown_series, drawdown_stats
from app.metrics.exposure import time_in_market
from app.metrics.periods import monthly_returns, yearly_returns
from app.metrics.returns import (
    cagr,
    calmar,
    daily_equity,
    daily_rate,
    sharpe,
    sortino,
    total_return,
    volatility,
)
from app.metrics.trades import trade_stats
from tests.data.conftest import make_bars
from tests.engine.bt_helpers import ALWAYS, NEVER, daily, qty, run, spec

D0 = dt.date(2024, 1, 1)
UTC = dt.UTC


def series(values: list[float], start: dt.date = D0) -> pd.Series:
    return pd.Series(values, index=[start + dt.timedelta(days=i) for i in range(len(values))])


def r(values: list[float]) -> pd.Series:
    return pd.Series(values, dtype=float)


# ---------------------------------------------------------------- returns


def test_total_return_and_cagr() -> None:
    # 2020-01-01 -> 2024-01-01 is 1461 days = exactly 4 x 365.25.
    eq = pd.Series(
        [100.0, 150.0, 200.0], index=[dt.date(2020, 1, 1), dt.date(2022, 1, 1), dt.date(2024, 1, 1)]
    )
    assert total_return(eq) == pytest.approx(1.0)
    assert cagr(eq) == pytest.approx(2**0.25 - 1)  # 18.92%
    assert cagr(series([100.0])) is None
    assert cagr(pd.Series([100.0, 0.0], index=[dt.date(2020, 1, 1), dt.date(2021, 1, 1)])) == -1.0


def test_volatility_sample_std_annualised() -> None:
    # mean 0, deviations +-0.01: sample variance 4 x 0.0001 / 3
    assert volatility(r([0.01, -0.01, 0.01, -0.01]), 252) == pytest.approx(
        math.sqrt(0.0004 / 3) * math.sqrt(252)
    )
    assert volatility(r([0.01]), 252) is None


def test_sharpe_by_hand() -> None:
    # mean 0.02, sample std 0.01 -> 2 per day -> 2 x sqrt(252) a year with rf = 0
    assert sharpe(r([0.01, 0.02, 0.03]), 0.0, 252) == pytest.approx(2 * math.sqrt(252))
    # rf: daily rate compounding to the annual one
    rf_d = 1.0645 ** (1 / 252) - 1
    assert daily_rate(0.0645, 252) == pytest.approx(rf_d)
    assert sharpe(r([0.01, 0.02, 0.03]), 0.0645, 252) == pytest.approx(
        (0.02 - rf_d) / 0.01 * math.sqrt(252)
    )
    assert sharpe(r([0.01, 0.01, 0.01]), 0.0, 252) is None  # zero volatility


def test_sortino_by_hand() -> None:
    # mean 0.005; downside RMS over all 4 periods = sqrt((0.01^2 + 0.02^2) / 4)
    expected = 0.005 / math.sqrt(0.0005 / 4) * math.sqrt(252)
    assert sortino(r([0.02, -0.01, 0.03, -0.02]), 0.0, 252) == pytest.approx(expected)
    assert sortino(r([0.01, 0.02]), 0.0, 252) is None  # no downside


def test_calmar() -> None:
    assert calmar(0.20, -0.10) == pytest.approx(2.0)
    assert calmar(0.20, 0.0) is None
    assert calmar(None, -0.1) is None


def test_daily_equity_takes_each_days_last_bar_and_prepends_capital() -> None:
    ts = pd.to_datetime(
        ["2024-01-01 03:45", "2024-01-01 09:55", "2024-01-02 03:45", "2024-01-02 09:55"], utc=True
    )
    curve = pd.DataFrame({"ts": ts, "equity": [101.0, 102.0, 99.0, 103.0]})
    eq = daily_equity(curve, 100.0)
    assert eq.to_dict() == {
        dt.date(2023, 12, 31): 100.0,
        dt.date(2024, 1, 1): 102.0,
        dt.date(2024, 1, 2): 103.0,
    }


# ---------------------------------------------------------------- drawdown

DD = series([100.0, 120.0, 90.0, 96.0, 130.0, 117.0])


def test_drawdown_by_hand() -> None:
    assert drawdown_series(DD).round(10).tolist() == [0, 0, -0.25, -0.2, 0, -0.1]
    s = drawdown_stats(DD)
    assert s.max_drawdown_pct == pytest.approx(-0.25)
    assert s.max_drawdown_value == 30
    assert (s.peak_date, s.trough_date, s.recovery_date) == (DD.index[1], DD.index[2], DD.index[4])
    # Under water from the peak (day 1) until back at 120+ (day 4): 3 days, 3 periods.
    assert (s.longest_duration_days, s.longest_duration_periods) == (3, 3)
    assert s.current_drawdown_pct == pytest.approx(-0.1)


def test_drawdown_value_can_come_from_a_smaller_percent_fall() -> None:
    s = drawdown_stats(series([100.0, 50.0, 1000.0, 800.0]))
    assert s.max_drawdown_pct == pytest.approx(-0.5)  # 100 -> 50
    assert s.max_drawdown_value == 200  # 1000 -> 800


def test_unrecovered_drawdown_runs_to_the_end() -> None:
    s = drawdown_stats(series([100.0, 90.0, 80.0, 85.0]))
    assert s.recovery_date is None
    assert (s.longest_duration_days, s.longest_duration_periods) == (3, 3)
    flat = drawdown_stats(series([100.0, 100.0, 110.0]))
    assert (flat.max_drawdown_pct, flat.max_drawdown_value, flat.longest_duration_days) == (0, 0, 0)
    assert flat.peak_date is None


# ---------------------------------------------------------------- trades


def make_trade(net: float, day: int, side: Side = "long") -> Trade:
    # entry 100, charges 1 + 1, so exit = 100 + net + 2 for a long
    entry = dt.datetime(2024, 1, 1, 3, 45, tzinfo=UTC) + dt.timedelta(days=day)
    exit_price = 100 + net + 2 if side == "long" else 100 - net - 2
    return Trade(
        "NSE:X",
        side,
        1,
        entry,
        100.0,
        entry + dt.timedelta(days=2),
        exit_price,
        1.0,
        1.0,
        "signal",
        2,
    )


def test_trade_stats_by_hand() -> None:
    pnls = [100, 200, -50, -50, -50, 300, 0]
    s = trade_stats([make_trade(p, i, "short" if i == 6 else "long") for i, p in enumerate(pnls)])
    assert (s.count, s.wins, s.losses) == (7, 3, 3)
    assert s.win_rate == pytest.approx(3 / 7)
    assert s.avg_win == pytest.approx(200)
    assert s.avg_loss == pytest.approx(-50)
    assert s.largest_win == pytest.approx(300)
    assert s.largest_loss == pytest.approx(-50)
    assert s.profit_factor == pytest.approx(600 / 150)
    assert s.expectancy == pytest.approx(450 / 7)
    assert (s.max_consecutive_wins, s.max_consecutive_losses) == (2, 3)
    assert s.avg_holding_time == dt.timedelta(days=2)
    assert s.avg_bars_held == 2
    assert s.total_charges == pytest.approx(14)
    assert s.net_pnl == pytest.approx(450)
    assert s.gross_pnl == pytest.approx(450 + 14)
    assert (s.long_count, s.short_count) == (6, 1)


def test_trade_stats_edge_cases() -> None:
    empty = trade_stats([])
    assert (empty.count, empty.win_rate, empty.profit_factor, empty.expectancy) == (
        0,
        None,
        None,
        None,
    )
    assert empty.total_charges == 0
    assert trade_stats([make_trade(10, 0)]).profit_factor == math.inf  # no losses


def test_streaks_follow_exit_order_not_input_order() -> None:
    trades = [make_trade(-1, 3), make_trade(5, 0), make_trade(-1, 1), make_trade(-1, 2)]
    assert trade_stats(trades).max_consecutive_losses == 3


# ---------------------------------------------------------------- exposure


def test_time_in_market_by_hand() -> None:
    ts = pd.date_range("2024-01-01 03:45", periods=10, freq="D", tz="UTC")
    curve = pd.DataFrame({"ts": ts, "equity": 1.0})
    trade = Trade(
        "NSE:X", "long", 1, ts[2].to_pydatetime(), 1, ts[4].to_pydatetime(), 1, 0, 0, "signal", 2
    )
    assert time_in_market(curve, [trade]) == pytest.approx(0.3)  # bars 2, 3, 4
    overlap = Trade(
        "NSE:Y", "long", 1, ts[3].to_pydatetime(), 1, ts[5].to_pydatetime(), 1, 0, 0, "signal", 2
    )
    assert time_in_market(curve, [trade, overlap]) == pytest.approx(0.4)  # union, not sum
    assert time_in_market(curve, []) == 0


# ---------------------------------------------------------------- benchmark


def bench_bars(closes: list[float], start: str = "2024-01-01") -> pd.DataFrame:
    days = pd.date_range(start, periods=len(closes), freq="D")
    return make_bars(
        [(f"{d:%Y-%m-%d} 09:15", c, c, c, c, 0) for d, c in zip(days, closes, strict=True)]
    )


def test_benchmark_buy_and_hold_on_the_same_days() -> None:
    strat = series([1000.0, 1000.0, 1000.0, 1000.0])  # dates D0..D0+3; D0 is "before the start"
    bars = bench_bars([100, 110, 99, 120])
    assert benchmark_equity(bars, strat).tolist() == pytest.approx([1000, 1100, 990, 1200])
    # A missing benchmark day is carried forward.
    gappy = bars.drop(index=2).reset_index(drop=True)
    assert benchmark_equity(gappy, strat).tolist() == pytest.approx([1000, 1100, 1100, 1200])


def test_benchmark_base_is_the_first_open_when_nothing_earlier() -> None:
    strat = series([1000.0, 1000.0, 1000.0], start=D0 - dt.timedelta(days=1))
    bars = make_bars(
        [("2024-01-01 09:15", 50, 55, 50, 55, 0), ("2024-01-02 09:15", 55, 60, 55, 60, 0)]
    )
    assert benchmark_equity(bars, strat).tolist() == pytest.approx([1000, 1100, 1200])


def test_beta_two_and_zero_alpha_for_a_2x_strategy() -> None:
    b = r([0.01, -0.02, 0.015, 0.005, -0.01])
    alpha, beta, corr = alpha_beta(2 * b, b, 0.0, 252)
    assert beta == pytest.approx(2)
    assert alpha == pytest.approx(0, abs=1e-12)
    assert corr == pytest.approx(1)
    # With a risk-free rate, a 2x-levered benchmark earns -rf of alpha: 2(b-rf) vs (2b - rf).
    alpha, beta, _ = alpha_beta(2 * b, b, 0.05, 252)
    assert beta == pytest.approx(2)
    assert alpha == pytest.approx(daily_rate(0.05, 252) * 252)


def test_constant_daily_edge_is_alpha() -> None:
    b = r([0.01, -0.02, 0.015, 0.005, -0.01])
    alpha, beta, _ = alpha_beta(b + 0.001, b, 0.065, 252)
    assert beta == pytest.approx(1)
    assert alpha == pytest.approx(0.001 * 252)


def test_compare_against_itself() -> None:
    bars = bench_bars([100, 110, 99, 120, 126])
    strat = series([1000.0, 1100.0, 990.0, 1200.0, 1260.0])
    c = compare("IDX", strat, bars, 0.0, 252)
    assert c.total_return == pytest.approx(0.26)
    assert c.excess_return == pytest.approx(0)
    assert c.beta == pytest.approx(1)
    assert c.alpha == pytest.approx(0, abs=1e-12)
    assert c.max_drawdown_pct == pytest.approx(-0.1)


# ---------------------------------------------------------------- periods


def test_monthly_and_yearly_returns_by_hand() -> None:
    eq = pd.Series(
        [100.0, 110.0, 121.0, 108.9, 119.79],
        index=[
            dt.date(2023, 12, 31),
            dt.date(2024, 1, 15),
            dt.date(2024, 1, 31),
            dt.date(2024, 2, 29),
            dt.date(2025, 3, 3),
        ],
    )
    table = monthly_returns(eq).astype(float)
    row = {year: table.loc[year].to_dict() for year in table.index}
    assert row[2024]["Jan"] == pytest.approx(0.21)  # 100 -> 121
    assert row[2024]["Feb"] == pytest.approx(-0.10)  # 121 -> 108.9
    assert row[2025]["Mar"] == pytest.approx(0.10)  # 108.9 -> 119.79 (from Feb's close)
    assert math.isnan(row[2024]["Mar"]) and math.isnan(row[2025]["Jan"])
    assert row[2024]["Year"] == pytest.approx(0.089)
    assert row[2025]["Year"] == pytest.approx(0.10)
    assert list(table.columns)[-1] == "Year" and len(table.columns) == 13
    # Compounding the months gives the year.
    assert (1 + row[2024]["Jan"]) * (1 + row[2024]["Feb"]) - 1 == pytest.approx(row[2024]["Year"])
    assert yearly_returns(eq).to_dict() == pytest.approx({2024: 0.089, 2025: 0.10})


# ---------------------------------------------------------------- end to end


def test_compute_metrics_on_a_buy_and_hold_run() -> None:
    bars = daily(
        [
            (100, 101, 99, 100),
            (102, 105, 101, 104),
            (104, 108, 103, 107),
            (107, 107, 100, 101),
            (101, 111, 101, 110),
        ]
    )
    result = run(spec(ALWAYS, sizing=qty(10)), bars)
    m = compute_metrics(result, bars, benchmark_name="NSE:TEST", risk_free_rate=0.0)
    assert m.trading_days == 5
    assert m.total_return == pytest.approx(80 / 100000)
    assert m.trades.count == 1 and m.trades.net_pnl == 80
    assert m.time_in_market == pytest.approx(4 / 5)
    # Equity 100000, 100020, 100050, 99990, 100080: worst fall 100050 -> 99990.
    assert m.drawdown.max_drawdown_value == pytest.approx(60)
    assert m.benchmark is not None
    assert m.benchmark.total_return == pytest.approx(0.10)  # closes 100 -> 110 (base = first open)
    json.dumps(m.as_dict())  # serialisable


def test_compute_metrics_when_nothing_trades() -> None:
    result = run(spec(NEVER), daily([(100, 100, 100, 100)] * 4))
    m = compute_metrics(result)
    assert (m.total_return, m.drawdown.max_drawdown_pct, m.time_in_market) == (0, 0, 0)
    assert m.sharpe is None and m.calmar is None  # zero volatility, zero drawdown
    # Every excess return is -rf, so the downside deviation is rf: Sortino = -sqrt(252).
    assert m.sortino == pytest.approx(-math.sqrt(252))
    assert m.trades.count == 0 and m.benchmark is None
    assert m.risk_free_rate == Settings().risk_free_rate


def test_risk_free_rate_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().risk_free_rate == pytest.approx(0.065)
    monkeypatch.setenv("RISK_FREE_RATE", "0.07")
    assert Settings().risk_free_rate == pytest.approx(0.07)
