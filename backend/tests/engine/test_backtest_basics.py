"""Hand-checked backtests: buy-and-hold, no trades, charges, slippage, fill modes."""

from __future__ import annotations

import pytest

from app.engine.charges import ChargesProfile, get_profile, load_profiles
from tests.engine.bt_helpers import ALWAYS, NEVER, daily, qty, run, spec

# open, high, low, close
FIVE_DAYS = daily(
    [
        (100, 101, 99, 100),
        (102, 105, 101, 104),
        (104, 108, 103, 107),
        (107, 107, 100, 101),
        (101, 111, 101, 110),
    ]
)


def test_buy_and_hold_by_hand() -> None:
    result = run(spec(ALWAYS, sizing=qty(10)), FIVE_DAYS)
    # Signal at day 1 close -> buy 10 at day 2 open (102). Held to the end: closed at 110.
    (trade,) = result.trades
    assert (trade.entry_price, trade.exit_price, trade.quantity) == (102, 110, 10)
    assert trade.exit_reason == "end_of_data"
    assert trade.gross_pnl == trade.net_pnl == 80
    assert trade.entry_time == FIVE_DAYS["ts"][1]
    assert trade.bars_held == 4
    # Cash after buying: 100000 - 1020 = 98980; equity = cash + 10 x close.
    assert result.equity_curve["equity"].tolist() == [100000, 100020, 100050, 99990, 100080]
    assert result.equity_curve["cash"].iloc[1] == 98980
    assert result.final_equity == 100080


def test_buy_and_hold_with_delivery_charges_by_hand() -> None:
    profile = ChargesProfile(
        name="hand",
        description="",
        segment="equity_delivery",
        brokerage_pct=0,
        brokerage_max=0,
        stt_buy_pct=0.1,
        stt_sell_pct=0.1,
        exchange_txn_pct=0.00297,
        sebi_per_crore=10,
        gst_pct=18,
        stamp_buy_pct=0.015,
        stamp_sell_pct=0,
        dp_per_sell=15.34,
    )
    result = run(spec(ALWAYS, sizing=qty(10)), FIVE_DAYS, charges=profile)
    (trade,) = result.trades
    # Buy turnover 1020: STT 1.02 + exchange 0.030294 + SEBI 0.00102
    #   + GST 18% x (0.030294 + 0.00102) = 0.00563652 + stamp 0.153  = 1.20995052
    assert trade.entry_charges == pytest.approx(1.20995052)
    # Sell turnover 1100: STT 1.1 + exchange 0.03267 + SEBI 0.0011
    #   + GST 18% x (0.03267 + 0.0011) = 0.0060786 + DP 15.34       = 16.4798486
    assert trade.exit_charges == pytest.approx(16.4798486)
    assert trade.net_pnl == pytest.approx(80 - 1.20995052 - 16.4798486)
    assert result.final_equity == pytest.approx(100000 + trade.net_pnl)


def test_never_trades() -> None:
    result = run(spec(NEVER), FIVE_DAYS, charges=get_profile("zerodha_equity_delivery"))
    assert result.trades == []
    assert result.total_charges == 0
    assert set(result.equity_curve["equity"]) == {100000}
    assert len(result.equity_curve) == 5
    assert not [e for e in result.events if e.kind in ("fill", "exit")]


def test_signal_close_mode_is_explicit_and_fills_at_the_signal_close() -> None:
    result = run(spec(ALWAYS, sizing=qty(10)), FIVE_DAYS, fill_mode="signal_close")
    assert result.trades[0].entry_price == 100  # day 1 close
    assert "SIGNAL-BAR CLOSE" in result.summary()["fill_mode"]
    assert "next bar open" in run(spec(NEVER), FIVE_DAYS).summary()["fill_mode"]


@pytest.mark.parametrize(
    ("slippage", "entry", "exit_"),
    [
        ({"type": "pct", "percent": 1}, 102 * 1.01, 110 * 0.99),
        ({"type": "ticks", "ticks": 2}, 102 + 2 * 0.05, 110 - 2 * 0.05),
    ],
)
def test_slippage_moves_fills_against_the_trade(
    slippage: dict[str, float], entry: float, exit_: float
) -> None:
    s = spec(ALWAYS, sizing=qty(10))
    s["backtest"]["slippage"] = slippage
    (trade,) = run(s, FIVE_DAYS).trades
    assert trade.entry_price == pytest.approx(entry)
    assert trade.exit_price == pytest.approx(exit_)


def test_signal_on_last_bar_is_never_filled() -> None:
    entry = {
        "type": "compare",
        "left": {"type": "price", "field": "close"},
        "op": "gt",
        "right": {"type": "constant", "value": 109},
    }
    result = run(spec(entry, sizing=qty(1)), FIVE_DAYS)
    assert result.trades == []
    assert any(e.kind == "cancel" and "no more data" in e.message for e in result.events)


def test_warmup_bars_before_start_date_do_not_trade() -> None:
    s = spec(ALWAYS, sizing=qty(10))
    s["backtest"]["start_date"] = "2024-01-03"  # day 3
    result = run(s, FIVE_DAYS)
    assert result.trades[0].entry_price == 107  # signal day 3 close -> day 4 open
    assert len(result.equity_curve) == 3


def test_charge_profiles_file() -> None:
    profiles = load_profiles()
    assert {"none", "zerodha_equity_delivery", "zerodha_equity_intraday"} <= set(profiles)
    intraday = profiles["zerodha_equity_intraday"]
    # Brokerage is capped at Rs 20 per order.
    assert intraday.for_fill(buy=True, price=1000, quantity=1000).brokerage == 20
    assert intraday.for_fill(buy=True, price=100, quantity=10).brokerage == pytest.approx(0.3)
    assert intraday.for_fill(buy=True, price=100, quantity=10).stt == 0  # STT on sells only
    with pytest.raises(ValueError, match="unknown charges profile 'nope'"):
        get_profile("nope")


def test_profile_segment_mismatch_warns() -> None:
    s = spec(NEVER)
    s["backtest"]["charges_profile"] = "zerodha_equity_intraday"
    assert any("is for equity_intraday" in w for w in run(s, FIVE_DAYS).warnings)


def test_warns_when_data_is_too_short_to_warm_up_before_start() -> None:
    from tests.engine.helpers import Ind, cmp

    result = run(spec(cmp(Ind("SMA", period=3), "gt", Ind("SMA", period=2))), FIVE_DAYS)
    assert any("only 0 bar(s) before start_date but warm-up needs 2" in w for w in result.warnings)
    assert run(spec(NEVER), FIVE_DAYS).warnings == []
