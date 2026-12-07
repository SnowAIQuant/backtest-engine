from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.compiler import CompileError, compile_strategy
from app.indicators import compute
from app.spec import parse_strategy
from tests.engine.helpers import Ind, K, P, closes, cmp, compiled, spec_dict, truths
from tests.indicators.conftest import synthetic_bars, to_bars

EXAMPLES = sorted((Path(__file__).resolve().parents[3] / "docs" / "examples").glob("*.json"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_compile_cleanly(path: Path) -> None:
    c = compile_strategy(parse_strategy(json.loads(path.read_text("utf-8"))))
    assert c.warnings == ()
    assert set(c.rules) <= {"entry.long", "entry.short", "exit.long", "exit.short"}


def test_indicators_are_deduplicated() -> None:
    ema20 = Ind("EMA", period=20)
    c = compiled(
        cmp(ema20, "crosses_above", Ind("EMA", period=50)),
        exit={
            "long": cmp(Ind("EMA", offset=3, period=20), "lt", P()),
            "stop_loss": {"type": "atr", "multiple": 2, "period": 14},
            "target": {"type": "atr", "multiple": 4, "period": 14},
        },
    )
    labels = [k.label() for k in c.indicators]
    assert labels == [
        "EMA(period=20, source=close)",
        "EMA(period=50, source=close)",
        "ATR(period=14)",
    ]
    ema20_series = [s for s in c.series if s.ind and s.ind.label().startswith("EMA(period=20")]
    assert len(ema20_series) == 1
    # Depth covers the deepest use: offset 3 in the exit (4 values) vs crossing (2 values).
    assert c.depths[c.series.index(ema20_series[0])] == 4
    assert c.named_series["exit.stop_loss.atr"] == c.named_series["exit.target.atr"]


def test_multi_output_indicator_shares_one_instance() -> None:
    macd: dict[str, Any] = {"fast": 12, "slow": 26, "signal": 9}
    c = compiled(
        cmp(
            Ind("MACD", output="macd", **macd),
            "crosses_above",
            Ind("MACD", output="signal", **macd),
        )
    )
    assert len(c.indicators) == 1 and len(c.series) == 2


@pytest.mark.parametrize(
    ("condition", "exit_", "expected"),
    [
        (cmp(P(), "gt", K(0)), {}, 1),
        (cmp(P(offset=5), "gt", K(0)), {}, 6),
        (cmp(P(), "crosses_above", Ind("SMA", offset=2, period=20)), {}, 23),
        (cmp(Ind("MACD", output="signal", fast=12, slow=26, signal=9), "gt", K(0)), {}, 34),
        (cmp(Ind("ADX", output="adx", source=None, period=14), "gt", K(25)), {}, 28),
        (cmp(P(), "gt", K(0)), {"stop_loss": {"type": "atr", "multiple": 2, "period": 14}}, 15),
    ],
)
def test_overall_warmup(condition: dict[str, Any], exit_: dict[str, Any], expected: int) -> None:
    assert compiled(condition, exit=exit_).warmup_bars == expected


REJECTED = [
    (cmp(Ind("RSI", period=14), "gt", P()), "cannot compare a 0-100 oscillator with a price"),
    (cmp(P("volume"), "gt", P()), "cannot compare a volume with a price"),
    (
        cmp(Ind("MACD", output="macd", fast=12, slow=26, signal=9), "gt", P()),
        "a price difference/distance with a price",
    ),
    (
        cmp(Ind("SUPERTREND", output="direction", source=None, period=10, multiplier=3), "gt", P()),
        "a +1/-1 direction with a price",
    ),
    (
        cmp(Ind("OBV", source=None), "gt", Ind("SMA", period=20, source="volume")),
        "on-balance volume with a volume",
    ),
    (
        cmp(Ind("ATR", source=None, period=14), "lt", P()),
        "a price difference/distance with a price",
    ),
    (cmp(Ind("RSI", period=14), "gt", K(150)), "150 is outside the 0-100 range"),
    (
        cmp(
            Ind("SUPERTREND", output="direction", source=None, period=10, multiplier=3), "eq", K(2)
        ),
        "not a direction",
    ),
    (cmp(P(), "gt", K(-5)), "-5 is negative"),
    (cmp(Ind("PCT_CHANGE", period=1), "lt", K(-100)), "impossible"),
    (cmp(P(), "gt", P()), "compares a value with itself"),
    (
        cmp(Ind("EMA", period=9), "crosses_above", Ind("EMA", period=9)),
        "compares a value with itself",
    ),
]


@pytest.mark.parametrize(("condition", "fragment"), REJECTED, ids=[r[1][:40] for r in REJECTED])
def test_incompatible_operands_rejected(condition: dict[str, Any], fragment: str) -> None:
    with pytest.raises(CompileError) as info:
        compiled(condition)
    assert fragment in str(info.value)
    assert "entry.long" in str(info.value)


def test_all_problems_reported_with_locations() -> None:
    bad = {
        "type": "all",
        "conditions": [cmp(P("volume"), "gt", P()), cmp(Ind("RSI", period=14), "lt", K(-1))],
    }
    with pytest.raises(CompileError) as info:
        compiled(bad)
    problems = info.value.problems
    assert len(problems) == 2
    assert problems[0].startswith("entry.long.conditions[0]: volume gt close")
    assert problems[1].startswith("entry.long.conditions[1]: RSI(period=14, source=close) lt -1")


def test_allowed_comparisons() -> None:
    compiled(cmp(P("volume"), "gt", Ind("SMA", period=20, source="volume")))
    compiled(
        cmp(
            Ind("RSI", period=14),
            "crosses_above",
            Ind("STOCH", output="k", source=None, k_period=14, k_smooth=3, d_period=3),
        )
    )
    compiled(cmp(P(), "gt", P(offset=1)))  # same series, different offset is fine
    compiled(cmp(Ind("MACD", output="histogram", fast=12, slow=26, signal=9), "gt", K(-3)))


def test_eq_on_continuous_values_warns() -> None:
    c = compiled(cmp(P(), "eq", Ind("SMA", period=5)))
    assert len(c.warnings) == 1 and "'eq' on continuous values" in c.warnings[0]
    d = compiled(
        cmp(Ind("SUPERTREND", output="direction", source=None, period=10, multiplier=3), "eq", K(1))
    )
    assert d.warnings == ()


def test_states_are_independent_per_instrument() -> None:
    c = compiled(cmp(P(), "gt", P(offset=1)))
    a, b = c.new_state(), c.new_state()
    for bar in closes([1, 2]):
        a.update(bar)
    b.update(closes([5])[0])
    assert a.evaluate("entry.long") is True
    assert b.truth("entry.long") is None


def test_bars_must_move_forward_in_time() -> None:
    state = compiled(cmp(P(), "gt", K(0))).new_state()
    bars = closes([1, 2])
    state.update(bars[1])
    with pytest.raises(ValueError, match="not after the previous bar"):
        state.update(bars[0])


def test_named_exit_series_tracks_atr() -> None:
    df = synthetic_bars(40, seed=2, intraday=False)
    c = compiled(
        cmp(P(), "gt", K(0)), exit={"stop_loss": {"type": "atr", "multiple": 2, "period": 5}}
    )
    state = c.new_state()
    expected = compute("ATR", df, {"period": 5})["value"]
    for i, bar in enumerate(to_bars(df)):
        state.update(bar)
        got = state.value("exit.stop_loss.atr")
        assert (np.isnan(got) and np.isnan(expected[i])) or got == pytest.approx(expected[i])


def test_rules_absent_from_spec_never_fire() -> None:
    state = compiled(cmp(P(), "gt", K(0))).new_state()
    state.update(closes([1])[0])
    assert state.evaluate("exit.short") is False
    assert state.signals() == {"entry.long": True}


# ---------- property: bar-by-bar evaluation equals an independent vectorized calculation ----------

DF = synthetic_bars(120, seed=9, intraday=False)
BARS = to_bars(DF)


def _series(operand: dict[str, Any]) -> np.ndarray:
    if operand["type"] == "price":
        values = DF[operand["field"]].to_numpy(dtype=float)
    else:
        values = compute(operand["ind"], DF, operand["params"], operand.get("source"))["value"]
    return np.asarray(pd.Series(values).shift(operand.get("offset", 0)), dtype=float)


operand_st = st.one_of(
    st.builds(
        lambda f, o: P(f, o), st.sampled_from(["close", "high", "low", "open"]), st.integers(0, 4)
    ),
    st.builds(lambda n, o: Ind("SMA", offset=o, period=n), st.integers(1, 15), st.integers(0, 4)),
    st.builds(lambda n, o: Ind("EMA", offset=o, period=n), st.integers(1, 15), st.integers(0, 4)),
)


@settings(max_examples=80, deadline=None)
@given(
    left=operand_st,
    right=operand_st,
    op=st.sampled_from(["gt", "gte", "lt", "lte", "crosses_above", "crosses_below"]),
)
def test_matches_vectorized_reference(left: dict[str, Any], right: dict[str, Any], op: str) -> None:
    if left == right:
        return
    c = compile_strategy(parse_strategy(spec_dict(cmp(left, op, right))))
    a, b = _series(left), _series(right)
    pa, pb = np.roll(a, 1), np.roll(b, 1)
    pa[0] = pb[0] = np.nan
    expected: list[bool | None] = []
    for i in range(len(a)):
        needed = [a[i], b[i]] + ([pa[i], pb[i]] if op.startswith("crosses") else [])
        if any(np.isnan(needed)):
            expected.append(None)
        elif op == "gt":
            expected.append(bool(a[i] > b[i]))
        elif op == "gte":
            expected.append(bool(a[i] >= b[i]))
        elif op == "lt":
            expected.append(bool(a[i] < b[i]))
        elif op == "lte":
            expected.append(bool(a[i] <= b[i]))
        elif op == "crosses_above":
            expected.append(bool(pa[i] <= pb[i] and a[i] > b[i]))
        else:
            expected.append(bool(pa[i] >= pb[i] and a[i] < b[i]))
    assert truths(c, BARS) == expected


def test_every_indicator_output_has_a_unit() -> None:
    from app.engine.units import indicator_unit
    from app.indicators import output_names
    from app.spec.indicators import INDICATORS

    for name, d in INDICATORS.items():
        for output in output_names(name):
            indicator_unit(name, output, "close" if d.uses_source else None)
