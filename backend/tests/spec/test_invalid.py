"""Invalid specs must fail, and the error must say where and why."""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from app.spec import format_errors, parse_strategy
from tests.spec.conftest import load_example

Spec = dict[str, Any]
Mutation = Callable[[Spec], None]


def errors_for(spec: Spec) -> str:
    with pytest.raises(ValidationError) as info:
        parse_strategy(spec)
    return "\n".join(format_errors(info.value))


def _set(path: str, value: Any) -> Mutation:
    def apply(spec: Spec) -> None:
        *head, last = path.split(".")
        node: Any = spec
        for key in head:
            node = node[int(key)] if isinstance(node, list) else node[key]
        node[last] = value

    return apply


def _delete(path: str) -> Mutation:
    def apply(spec: Spec) -> None:
        *head, last = path.split(".")
        node: Any = spec
        for key in head:
            node = node[key]
        del node[last]

    return apply


def _chain(*mutations: Mutation) -> Mutation:
    def apply(spec: Spec) -> None:
        for m in mutations:
            m(spec)

    return apply


EMA_CASES: list[tuple[str, Mutation, list[str]]] = [
    (
        "unknown indicator",
        _set("entry.long.left.ind", "RSX"),
        ["entry.long.left", "'RSX'", "'RSI'"],
    ),
    (
        "missing indicator param",
        _set("entry.long.left.params", {}),
        ["entry.long.left.params.period", "Field required"],
    ),
    (
        "unknown indicator param",
        _set("entry.long.left.params", {"period": 20, "length": 3}),
        ["entry.long.left.params.length", "Extra inputs are not permitted"],
    ),
    (
        "param out of range",
        _set("entry.long.left.params.period", 0),
        ["entry.long.left.params.period", "greater than or equal to 1"],
    ),
    (
        "float for integer param",
        _set("entry.long.left.params.period", 20.5),
        ["entry.long.left.params.period", "valid integer"],
    ),
    (
        "missing source",
        _delete("entry.long.left.source"),
        ["entry.long.left.source", "Field required"],
    ),
    (
        "output on single-output indicator",
        _set("entry.long.left.output", "upper"),
        ["entry.long.left.output", "Extra inputs"],
    ),
    (
        "unknown operand type",
        _set("entry.long.left", {"type": "magic"}),
        ["entry.long.left", "'magic'", "'price'", "'constant'", "'indicator'"],
    ),
    (
        "unknown comparison op",
        _set("entry.long.op", "above"),
        ["entry.long.op", "'crosses_above'"],
    ),
    (
        "unknown condition type",
        _set("entry.long.type", "xor"),
        ["entry.long", "'xor'", "'all'", "'any'", "'not'", "'compare'"],
    ),
    (
        "two constants",
        _set(
            "entry.long",
            {
                "type": "compare",
                "left": {"type": "constant", "value": 1},
                "op": "gt",
                "right": {"type": "constant", "value": 2},
            },
        ),
        ["entry.long", "two constants"],
    ),
    ("empty all group", _set("entry.long", {"type": "all", "conditions": []}), ["at least 1"]),
    ("negative offset", _set("entry.long.left.offset", -1), ["entry.long.left.offset"]),
    ("no entry sides", _set("entry", {}), ["entry", "at least one of 'long' or 'short'"]),
    (
        "short in delivery",
        lambda s: s["entry"].__setitem__("short", s["entry"]["long"]),
        ["short entries are only allowed", "equity_intraday"],
    ),
    (
        "exit side without entry",
        lambda s: s["exit"].__setitem__("short", s["exit"]["long"]),
        ["exit.short is set but there is no entry.short"],
    ),
    (
        "unknown timeframe",
        _set("timeframe", "2h"),
        ["timeframe", "'1m'", "'1d'"],
    ),
    (
        "unknown segment",
        _set("universe.segment", "futures"),
        ["universe.segment", "'equity_intraday'"],
    ),
    ("empty universe", _set("universe.instruments", []), ["universe.instruments", "at least 1"]),
    (
        "duplicate instrument",
        _set(
            "universe.instruments",
            [{"type": "equity", "exchange": "NSE", "symbol": "SBIN"}] * 2,
        ),
        ["NSE:SBIN is listed twice"],
    ),
    (
        "lower-case symbol",
        _set("universe.instruments.0.symbol", "reliance"),
        ["universe.instruments.0.symbol", "pattern"],
    ),
    (
        "dates reversed",
        _set("backtest.end_date", "2017-01-01"),
        ["backtest", "must be before end_date"],
    ),
    ("zero capital", _set("backtest.initial_capital", 0), ["backtest.initial_capital"]),
    (
        "unknown slippage type",
        _set("backtest.slippage", {"type": "bps", "bps": 5}),
        ["backtest.slippage", "'pct'", "'ticks'"],
    ),
    (
        "risk sizing without stop",
        _chain(_delete("exit.stop_loss"), _set("sizing", {"type": "risk_percent", "percent": 1})),
        ["risk_percent", "needs exit.stop_loss"],
    ),
    (
        "risk-reward target without stop",
        _chain(_delete("exit.stop_loss"), _set("exit.target", {"type": "risk_reward", "ratio": 2})),
        ["exit", "risk_reward", "stop_loss"],
    ),
    (
        "stop with unknown kind",
        _set("exit.stop_loss", {"type": "percent", "value": 2}),
        ["exit.stop_loss", "'pct'", "'points'", "'atr'"],
    ),
    (
        "session on daily timeframe",
        _set("session", {"max_trades_per_day": 2}),
        ["session rules are only allowed with intraday timeframes"],
    ),
    (
        "square-off on delivery",
        _set("exit.square_off_time", "15:15"),
        ["square_off_time is only allowed in segment 'equity_intraday'"],
    ),
    (
        "VWAP on daily",
        _set("entry.long.right", {"type": "indicator", "ind": "VWAP", "params": {}}),
        ["entry.long: VWAP needs an intraday timeframe"],
    ),
    (
        "MACD fast >= slow",
        _set(
            "entry.long.left",
            {
                "type": "indicator",
                "ind": "MACD",
                "params": {"fast": 26, "slow": 12, "signal": 9},
                "source": "close",
                "output": "macd",
            },
        ),
        ["entry.long.left.params", "'fast' (26) must be less than 'slow' (12)"],
    ),
    (
        "MACD missing output",
        _set(
            "entry.long.left",
            {
                "type": "indicator",
                "ind": "MACD",
                "params": {"fast": 12, "slow": 26, "signal": 9},
                "source": "close",
            },
        ),
        ["entry.long.left.output", "Field required"],
    ),
    (
        "unknown top-level key",
        _set("strategy_code", "print('hi')"),
        ["strategy_code", "Extra inputs are not permitted"],
    ),
    ("wrong spec version", _set("spec_version", "2.0"), ["spec_version", "'1.0'"]),
    (
        "fixed capital above initial capital",
        _set("sizing", {"type": "fixed_capital", "amount": 5_000_000}),
        ["exceeds initial_capital"],
    ),
]


@pytest.mark.parametrize(
    ("mutate", "expected"), [(m, e) for _, m, e in EMA_CASES], ids=[c[0] for c in EMA_CASES]
)
def test_invalid_daily_spec(ema: Spec, mutate: Mutation, expected: list[str]) -> None:
    mutate(ema)
    message = errors_for(ema)
    for fragment in expected:
        assert fragment in message, f"{fragment!r} not in:\n{message}"


INTRADAY_CASES: list[tuple[str, Mutation, list[str]]] = [
    (
        "intraday without square-off",
        _delete("exit.square_off_time"),
        ["requires exit.square_off_time"],
    ),
    ("intraday on daily bars", _set("timeframe", "1d"), ["needs an intraday timeframe, not '1d'"]),
    (
        "square-off after window end",
        _set("exit.square_off_time", "15:25"),
        ["square_off_time 15:25 must be after 09:30 and no later than 15:15"],
    ),
    (
        "badly formatted time",
        _set("exit.square_off_time", "3:15 PM"),
        ["exit.square_off_time", "pattern"],
    ),
    (
        "window outside market hours",
        _set("session.trading_window", {"start": "09:00", "end": "15:15"}),
        ["session.trading_window", "within market hours 09:15-15:30"],
    ),
    (
        "window reversed",
        _set("session.trading_window", {"start": "14:00", "end": "10:00"}),
        ["session.trading_window", "must be before end"],
    ),
    (
        "entry cutoff outside window",
        _set("session.no_new_entries_after", "15:20"),
        ["session", "no_new_entries_after 15:20"],
    ),
    ("zero max trades", _set("session.max_trades_per_day", 0), ["session.max_trades_per_day"]),
    (
        "opening range not a timeframe multiple",
        _set(
            "entry.long.right",
            {
                "type": "indicator",
                "ind": "OPENING_RANGE",
                "params": {"minutes": 12},
                "output": "high",
            },
        ),
        ["OPENING_RANGE minutes (12) must be a multiple of the timeframe (5 min)"],
    ),
    (
        "source on indicator without source",
        _set("entry.long.right.source", "close"),
        ["entry.long.right.source", "Extra inputs"],
    ),
    (
        "bad output name",
        _set("entry.long.right.output", "upper"),
        ["entry.long.right.output", "'value'", "'direction'"],
    ),
]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [(m, e) for _, m, e in INTRADAY_CASES],
    ids=[c[0] for c in INTRADAY_CASES],
)
def test_invalid_intraday_spec(intraday: Spec, mutate: Mutation, expected: list[str]) -> None:
    mutate(intraday)
    message = errors_for(intraday)
    for fragment in expected:
        assert fragment in message, f"{fragment!r} not in:\n{message}"


def test_deep_nesting_is_rejected(ema: Spec) -> None:
    node = ema["entry"]["long"]
    for _ in range(10):
        node = {"type": "not", "condition": node}
    ema["entry"]["long"] = node
    assert "nested 11 levels deep; max is 8" in errors_for(ema)


def test_multiple_cross_errors_reported_together(intraday: Spec) -> None:
    intraday["timeframe"] = "1d"
    del intraday["exit"]["square_off_time"]
    message = errors_for(intraday)
    assert "needs an intraday timeframe" in message
    assert "requires exit.square_off_time" in message


def test_specs_are_immutable(ema: Spec) -> None:
    spec = parse_strategy(ema)
    with pytest.raises(ValidationError):
        spec.timeframe = "5m"  # type: ignore[misc]


def test_example_loader_returns_fresh_copies() -> None:
    a = load_example("ema_crossover")
    a["timeframe"] = "5m"
    assert load_example("ema_crossover")["timeframe"] == "1d"
