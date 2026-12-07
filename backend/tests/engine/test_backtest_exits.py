"""Stops, targets, trailing stops, gaps, time exits, square-off."""

from __future__ import annotations

from typing import Any

import pytest

from app.data.calendar import IST
from tests.engine.bt_helpers import ALWAYS, daily, intraday, intraday_spec, qty, run, spec
from tests.engine.helpers import K, P, cmp

ONE_SHOT = cmp(P(), "crosses_above", K(99.5))  # fires on day 2's close only (99 -> 100)
FIRST = (99, 99, 99, 99)
ENTRY_DAY = (100, 100, 100, 100)  # signal on its close; fill next open


def exits(**rules: Any) -> dict[str, Any]:
    return spec(ONE_SHOT, sizing=qty(10), exit=rules)


def one_trade(rules: dict[str, Any], *rows: tuple[float, float, float, float]):  # type: ignore[no-untyped-def]
    result = run(exits(**rules), daily([FIRST, ENTRY_DAY, *rows]))
    assert len(result.trades) == 1
    return result.trades[0], result


STOP5 = {"type": "pct", "percent": 5}  # entry 100 -> stop 95
TARGET10 = {"type": "pct", "percent": 10}  # entry 100 -> target 110


def test_stop_loss_fills_at_the_stop() -> None:
    trade, _ = one_trade({"stop_loss": STOP5}, (100, 102, 98, 101), (99, 100, 94, 96))
    assert (trade.exit_price, trade.exit_reason) == (95, "stop_loss")
    assert trade.net_pnl == -50


def test_target_fills_at_the_target() -> None:
    trade, _ = one_trade({"target": TARGET10}, (100, 102, 98, 101), (103, 111, 102, 108))
    assert (trade.exit_price, trade.exit_reason) == (110, "target")


def test_same_bar_stop_and_target_assumes_stop_first() -> None:
    trade, result = one_trade(
        {"stop_loss": STOP5, "target": TARGET10}, (100, 102, 98, 101), (100, 112, 94, 105)
    )
    assert (trade.exit_price, trade.exit_reason) == (95, "stop_loss")
    assert any("stop assumed first" in e.message for e in result.events)


def test_gap_through_stop_fills_at_the_open() -> None:
    trade, result = one_trade({"stop_loss": STOP5}, (100, 102, 98, 101), (90, 93, 88, 92))
    assert (trade.exit_price, trade.exit_reason) == (90, "stop_loss")
    assert any("gap" in e.message for e in result.events)


def test_gap_through_target_fills_at_the_open() -> None:
    trade, _ = one_trade({"target": TARGET10}, (100, 102, 98, 101), (115, 118, 114, 116))
    assert (trade.exit_price, trade.exit_reason) == (115, "target")


def test_stop_checked_on_the_entry_bar_itself() -> None:
    trade, _ = one_trade({"stop_loss": STOP5}, (100, 101, 94, 96))
    assert (trade.exit_price, trade.exit_reason, trade.bars_held) == (95, "stop_loss", 0)


def test_short_stop_and_target_mirror() -> None:
    s = intraday_spec(
        cmp(P(), "gt", K(0)), sizing=qty(10), exit={"stop_loss": STOP5, "target": TARGET10}
    )
    s["entry"] = {"short": cmp(P(), "crosses_below", K(100.5))}
    bars = intraday(
        [
            ("2024-01-01 09:15", 101, 101, 101, 101),
            ("2024-01-01 09:20", 100, 100, 100, 100),  # short signal
            ("2024-01-01 09:25", 100, 104, 99, 103),  # short entry at 100: stop 105, target 90
            ("2024-01-01 09:30", 103, 106, 102, 104),  # high 106 >= 105: stopped
        ]
    )
    (trade,) = run(s, bars).trades
    assert (trade.side, trade.entry_price, trade.exit_price, trade.exit_reason) == (
        "short",
        100,
        105,
        "stop_loss",
    )
    assert trade.net_pnl == -50


def test_trailing_stop_uses_the_peak_of_completed_bars() -> None:
    trail = {"trailing_stop": {"type": "pct", "percent": 10}}
    trade, _ = one_trade(
        trail,
        (100, 120, 100, 118),  # entry at 100; peak after this bar: 120 -> trail 108
        (118, 130, 115, 125),  # low 115 > 108: survives, even though 130 x 0.9 = 117 > 115
        (125, 126, 116, 120),  # peak now 130 -> trail 117; low 116 hits it
    )
    assert (trade.exit_price, trade.exit_reason) == (117, "trailing_stop")


def test_tighter_of_stop_and_trail_wins() -> None:
    rules = {"stop_loss": STOP5, "trailing_stop": {"type": "points", "points": 3}}
    trade, _ = one_trade(rules, (100, 110, 100, 109), (109, 109, 104, 105))
    # Trail 110 - 3 = 107 is tighter than the 95 stop.
    assert (trade.exit_price, trade.exit_reason) == (107, "trailing_stop")


def test_atr_stop_uses_the_signal_bar_atr() -> None:
    rows = [(100, 102, 98, 100)] * 3 + [
        (100, 102, 98, 101),
        (101, 102, 99, 100),
        (100, 100, 90, 92),
    ]
    entry = cmp(P(), "crosses_above", K(100.5))  # fires on bar 4
    s = spec(entry, sizing=qty(1), exit={"stop_loss": {"type": "atr", "multiple": 1, "period": 2}})
    result = run(s, daily(rows))
    (trade,) = result.trades
    # Every true range is 4 (high-low 4, closes inside), so ATR(2) on the signal bar is 4:
    # entry 101 -> stop 97.
    assert trade.entry_price == 101
    assert (trade.exit_price, trade.exit_reason) == (97, "stop_loss")


def test_time_exit_after_n_bars() -> None:
    trade, _ = one_trade(
        {"time_exit": {"type": "bars", "bars": 2}},
        (100, 101, 99, 100),
        (101, 102, 100, 101),
        (103, 104, 102, 103),
    )
    # Entered at bar 3 open, held bars 3 and 4 -> exit at bar 5 open.
    assert (trade.exit_price, trade.exit_reason, trade.bars_held) == (103, "time_exit", 2)


def test_signal_exit_fills_next_open() -> None:
    rules = {"long": cmp(P(), "lt", K(97))}
    trade, _ = one_trade(rules, (100, 101, 96, 96), (95, 96, 94, 95))
    assert (trade.exit_price, trade.exit_reason) == (95, "signal")


# ---------- intraday square-off ----------

DAY1 = [
    ("2024-01-01 15:05", 100, 100, 100, 100),
    ("2024-01-01 15:10", 101, 102, 100, 102),
    ("2024-01-01 15:15", 103, 104, 102, 104),
    ("2024-01-01 15:20", 104, 105, 103, 105),
    ("2024-01-02 09:15", 110, 111, 109, 110),
]


def test_square_off_at_configured_time() -> None:
    result = run(intraday_spec(ALWAYS, sizing=qty(10)), intraday(DAY1))
    first = result.trades[0]
    assert first.entry_price == 101  # signal 15:05 -> fill 15:10 open
    assert (first.exit_price, first.exit_reason) == (103, "square_off")  # 15:15 open
    assert first.exit_time.astimezone(IST).strftime("%H:%M") == "15:15"
    # No signals at/after 15:15, so nothing is carried overnight.
    assert all(
        t.entry_time.astimezone(IST).date() == t.exit_time.astimezone(IST).date()
        for t in result.trades
    )
    assert len(result.trades) == 1  # the 09:15 next-day signal can't fill: data ends


def test_entry_that_would_fill_at_square_off_is_cancelled() -> None:
    entry = cmp(P(), "crosses_above", K(101))  # fires at 15:10 close
    result = run(intraday_spec(entry, sizing=qty(10)), intraday(DAY1))
    assert result.trades == []
    assert any(e.kind == "cancel" and "square-off" in e.message for e in result.events)


def test_missing_square_off_bar_still_closes_same_day() -> None:
    bars = intraday(
        [
            ("2024-01-01 14:00", 100, 100, 100, 100),
            ("2024-01-01 14:05", 101, 101, 101, 101),
            ("2024-01-02 09:15", 90, 90, 90, 90),  # no bars between 14:05 and the next day
        ]
    )
    (trade,) = run(intraday_spec(cmp(P(), "lt", K(100.5)), sizing=qty(1)), bars).trades
    assert (trade.exit_price, trade.exit_reason) == (101, "square_off")
    assert trade.exit_time.astimezone(IST).strftime("%m-%d %H:%M") == "01-01 14:05"


def test_session_rules() -> None:
    rows = [
        (f"2024-01-01 {h}", 100, 100, 100, 100)
        for h in ("09:15", "09:20", "09:25", "09:30", "09:35", "09:40", "09:45")
    ]
    session = {
        "trading_window": {"start": "09:20", "end": "15:15"},
        "no_new_entries_after": "09:40",
        "max_trades_per_day": 2,
    }
    s = intraday_spec(ALWAYS, sizing=qty(1), exit={"long": ALWAYS}, session=session)
    result = run(s, intraday(rows))
    entries = [t.entry_time.astimezone(IST).strftime("%H:%M") for t in result.trades]
    # 09:15 is outside the window; signal 09:20 -> fill 09:25, exit signal 09:25 -> 09:30;
    # signal 09:30 -> fill 09:35, exit at 09:40; then the 2-trades limit (and cut-off) block.
    assert entries == ["09:25", "09:35"]
    messages = " | ".join(e.message for e in result.events if e.kind == "skip")
    assert "outside the trading window" in messages
    assert "max 2 trade(s) per day" in messages or "no new entries after 09:40" in messages


@pytest.mark.parametrize("fill_mode", ["next_open", "signal_close"])
def test_no_position_survives_the_day(fill_mode: str) -> None:
    rows = []
    for day in ("2024-01-01", "2024-01-02"):
        for i in range(75):
            minutes = 9 * 60 + 15 + 5 * i
            rows.append(
                (f"{day} {minutes // 60:02d}:{minutes % 60:02d}", 100 + i % 3, 103, 98, 100 + i % 2)
            )
    s = intraday_spec(
        cmp(P(), "gt", P(offset=1)), sizing=qty(1), exit={"long": cmp(P(), "lt", P(offset=1))}
    )
    result = run(s, intraday(rows), fill_mode=fill_mode)  # type: ignore[arg-type]
    assert result.trades
    for t in result.trades:
        assert t.entry_time.astimezone(IST).date() == t.exit_time.astimezone(IST).date()
        assert t.exit_time.astimezone(IST).strftime("%H:%M") <= "15:15"
