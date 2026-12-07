"""Position sizing, lot sizes and buying power."""

from __future__ import annotations

from typing import Any

import pytest

from app.engine.risk import round_to_lot
from tests.engine.bt_helpers import ALWAYS, daily, intraday, intraday_spec, run, spec
from tests.engine.helpers import P, cmp

BARS = daily([(100, 100, 100, 100)] * 4)


def entry_qty(
    sizing: dict[str, Any],
    *,
    lot_size: int = 1,
    capital: float = 100000,
    exit_: dict[str, Any] | None = None,
) -> int:
    s = spec(ALWAYS, sizing=sizing, exit=exit_ or {})
    s["backtest"]["initial_capital"] = capital
    result = run(s, BARS, lot_size=lot_size)
    return result.trades[0].quantity if result.trades else 0


@pytest.mark.parametrize(
    ("sizing", "lot", "expected"),
    [
        ({"type": "fixed_quantity", "quantity": 120}, 1, 120),
        ({"type": "fixed_quantity", "quantity": 120}, 50, 100),  # rounded down to whole lots
        ({"type": "fixed_capital", "amount": 26000}, 1, 260),
        ({"type": "fixed_capital", "amount": 26000}, 50, 250),
        ({"type": "fixed_capital", "amount": 150.5}, 1, 1),  # no fractional shares
        ({"type": "percent_equity", "percent": 10}, 1, 100),  # 10% of 100000 at 100
        ({"type": "percent_equity", "percent": 10}, 75, 75),
    ],
)
def test_sizing_and_lots(sizing: dict[str, Any], lot: int, expected: int) -> None:
    assert entry_qty(sizing, lot_size=lot) == expected


def test_risk_percent_sizing() -> None:
    # Risk 1% of 100000 = 1000; stop 2% of 100 = 2 per share -> 500 shares.
    sizing = {"type": "risk_percent", "percent": 1}
    assert entry_qty(sizing, exit_={"stop_loss": {"type": "pct", "percent": 2}}) == 500
    assert entry_qty(sizing, exit_={"stop_loss": {"type": "points", "points": 3}}) == 333


def test_size_below_one_lot_is_skipped_with_an_event() -> None:
    s = spec(ALWAYS, sizing={"type": "fixed_quantity", "quantity": 30})
    result = run(s, BARS, lot_size=50)
    assert result.trades == []
    assert any("size rounds to 0 (lot size 50)" in e.message for e in result.events)


def test_entry_is_cut_to_buying_power() -> None:
    s = spec(ALWAYS, sizing={"type": "fixed_quantity", "quantity": 5000})
    s["backtest"]["initial_capital"] = 100000
    result = run(s, BARS)
    assert result.trades[0].quantity == 1000  # 100000 / 100
    assert any(e.kind == "resize" for e in result.events)
    s["backtest"]["charges_profile"] = "zerodha_equity_delivery"
    result = run(s, BARS)
    assert result.trades[0].quantity == 998  # charges must fit too
    assert result.equity_curve["cash"].min() >= 0


def test_short_needs_buying_power_too() -> None:
    s = intraday_spec(ALWAYS, sizing={"type": "fixed_quantity", "quantity": 5000})
    s["entry"] = {"short": cmp(P(), "gt", P(offset=1))}
    s["backtest"]["initial_capital"] = 10000
    bars = intraday(
        [
            ("2024-01-01 09:15", 100, 100, 100, 100),
            ("2024-01-01 09:20", 101, 101, 101, 101),
            ("2024-01-01 09:25", 100, 100, 100, 100),
        ]
    )
    (trade,) = run(s, bars).trades
    assert trade.side == "short" and trade.quantity == 100  # 10000 / 100 (fill at next open)


def test_round_to_lot() -> None:
    assert [round_to_lot(q, 25) for q in (0, 24.9, 25, 49.99, 50, -3)] == [0, 0, 25, 25, 50, 0]
    assert round_to_lot(3 - 1e-12, 1) == 3  # float noise does not cost a share
