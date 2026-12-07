"""Builders for compiler tests: tiny specs, operands and bar series."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pandas as pd

from app.data.types import Bar
from app.engine.compiler import CompiledStrategy, compile_strategy
from app.engine.logic import Truth
from app.spec import parse_strategy
from tests.data.conftest import make_bars
from tests.indicators.conftest import to_bars

Json = dict[str, Any]


def P(field: str = "close", offset: int = 0) -> Json:  # noqa: N802
    op: Json = {"type": "price", "field": field}
    if offset:
        op["offset"] = offset
    return op


def K(value: float) -> Json:  # noqa: N802
    return {"type": "constant", "value": value}


def Ind(  # noqa: N802 - short builder name reads like the spec
    ind: str,
    offset: int = 0,
    output: str | None = None,
    source: str | None = "close",
    **params: Any,
) -> Json:
    op: Json = {"type": "indicator", "ind": ind, "params": params}
    if source is not None:
        op["source"] = source
    if output is not None:
        op["output"] = output
    if offset:
        op["offset"] = offset
    return op


def cmp(left: Json, op: str, right: Json) -> Json:
    return {"type": "compare", "left": left, "op": op, "right": right}


def all_(*c: Json) -> Json:
    return {"type": "all", "conditions": list(c)}


def any_(*c: Json) -> Json:
    return {"type": "any", "conditions": list(c)}


def not_(c: Json) -> Json:
    return {"type": "not", "condition": c}


def spec_dict(entry_long: Json, **overrides: Any) -> Json:
    spec: Json = {
        "spec_version": "1.0",
        "metadata": {"name": "test", "version": 1, "created_by": "tests"},
        "universe": {
            "instruments": [{"type": "equity", "exchange": "NSE", "symbol": "TEST"}],
            "segment": "equity_delivery",
        },
        "timeframe": "1d",
        "entry": {"long": entry_long},
        "exit": {},
        "sizing": {"type": "fixed_quantity", "quantity": 1},
        "backtest": {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "initial_capital": 100000,
            "slippage": {"type": "pct", "percent": 0},
            "charges_profile": "none",
        },
    }
    for key, value in overrides.items():
        spec[key] = value
    return spec


def compiled(entry_long: Json, **overrides: Any) -> CompiledStrategy:
    return compile_strategy(parse_strategy(spec_dict(entry_long, **overrides)))


def closes(values: Sequence[float]) -> list[Bar]:
    days = pd.date_range("2024-01-01", periods=len(values), freq="D")
    df = make_bars(
        [(f"{d:%Y-%m-%d} 09:15", v, v, v, v, 100) for d, v in zip(days, values, strict=True)]
    )
    return to_bars(df)


def truths(c: CompiledStrategy, bars: Sequence[Bar], rule: str = "entry.long") -> list[Truth]:
    state = c.new_state()
    out: list[Truth] = []
    for bar in bars:
        state.update(bar)
        out.append(state.truth(rule))
    return out


def fires(c: CompiledStrategy, bars: Sequence[Bar], rule: str = "entry.long") -> list[bool]:
    state = c.new_state()
    out: list[bool] = []
    for bar in bars:
        state.update(bar)
        out.append(state.evaluate(rule))
    return out
