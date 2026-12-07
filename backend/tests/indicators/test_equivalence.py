"""Vectorized and incremental implementations must produce the same values."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.indicators import IMPLEMENTATIONS, Context
from app.spec.indicators import INDICATORS
from tests.indicators.conftest import (
    default_params,
    run_incremental,
    run_vectorized,
    source_for,
    synthetic_bars,
)

INTRADAY = synthetic_bars(600, seed=3)
CTX_5M = Context(timeframe_minutes=5)

CASES: list[tuple[str, dict[str, Any]]] = [(name, default_params(name)) for name in INDICATORS]
CASES += [
    ("SMA", {"period": 1}),
    ("EMA", {"period": 1}),
    ("RSI", {"period": 1}),
    ("MACD", {"fast": 2, "slow": 3, "signal": 1}),
    ("BBANDS", {"period": 2, "std_dev": 0.5}),
    ("ATR", {"period": 1}),
    ("ADX", {"period": 2}),
    ("STOCH", {"k_period": 1, "k_smooth": 1, "d_period": 1}),
    ("SUPERTREND", {"period": 3, "multiplier": 0.5}),
    ("DONCHIAN", {"period": 1}),
    ("PCT_CHANGE", {"period": 10}),
    ("OPENING_RANGE", {"minutes": 5}),
    ("OPENING_RANGE", {"minutes": 60}),
    ("OPENING_RANGE", {"minutes": 17}),  # not a multiple of the timeframe
]


def assert_equivalent(name: str, params: dict[str, Any], df: Any, ctx: Context) -> None:
    source = source_for(name)
    vec = run_vectorized(name, df, params, source, ctx)
    inc = run_incremental(name, df, params, source, ctx)
    for output in vec:
        v, i = vec[output], inc[output]
        assert np.array_equal(np.isnan(v), np.isnan(i)), f"{name}.{output}: NaN positions differ"
        np.testing.assert_allclose(
            v, i, rtol=1e-9, atol=1e-9, equal_nan=True, err_msg=f"{name}.{output}"
        )


def test_every_registered_indicator_is_implemented() -> None:
    assert set(IMPLEMENTATIONS) == set(INDICATORS)


@pytest.mark.parametrize(("name", "params"), CASES, ids=[f"{n}{p}" for n, p in CASES])
def test_vectorized_equals_incremental(name: str, params: dict[str, Any]) -> None:
    assert_equivalent(name, params, INTRADAY, CTX_5M)


@settings(max_examples=40, deadline=None)
@given(
    name=st.sampled_from(sorted(INDICATORS)),
    n=st.integers(0, 160),
    seed=st.integers(0, 10_000),
    data=st.data(),
)
def test_equivalence_property(name: str, n: int, seed: int, data: st.DataObject) -> None:
    params: dict[str, Any] = {}
    for pname, p in INDICATORS[name].params.items():
        if p.kind is int:
            params[pname] = data.draw(st.integers(int(p.ge), min(int(p.le), 40)), label=pname)
        else:
            params[pname] = data.draw(st.floats(p.ge, min(p.le, 5.0)), label=pname)
    if name == "MACD" and params["fast"] >= params["slow"]:
        params["fast"], params["slow"] = params["slow"], params["fast"] + 1
        if params["fast"] == params["slow"]:
            params["slow"] += 1
    df = synthetic_bars(n, seed=seed)
    # Occasionally flatten prices to exercise "undefined" (NaN) paths.
    if n and seed % 3 == 0:
        df.loc[: n // 2, ["open", "high", "low", "close"]] = 100.0
    assert_equivalent(name, params, df, CTX_5M)
