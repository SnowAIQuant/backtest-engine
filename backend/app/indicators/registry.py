"""Implementations for every indicator in the spec registry (``app.spec.indicators``)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from app.indicators import momentum, moving_averages, ranges, trend, volatility, volume
from app.indicators.base import Array, Context, Incremental, Params
from app.spec.indicators import INDICATORS

Vectorized = Callable[[pd.DataFrame, Params, str, Context], dict[str, Array]]
Factory = Callable[[Params, str, Context], Incremental]


@dataclass(frozen=True)
class Implementation:
    vectorized: Vectorized
    incremental: Factory


IMPLEMENTATIONS: Mapping[str, Implementation] = {
    "SMA": Implementation(moving_averages.sma, moving_averages.SMA),
    "EMA": Implementation(moving_averages.ema, moving_averages.EMA),
    "WMA": Implementation(moving_averages.wma, moving_averages.WMA),
    "RSI": Implementation(momentum.rsi, momentum.RSI),
    "MACD": Implementation(momentum.macd, momentum.MACD),
    "STOCH": Implementation(momentum.stoch, momentum.STOCH),
    "PCT_CHANGE": Implementation(momentum.pct_change, momentum.PCT_CHANGE),
    "BBANDS": Implementation(volatility.bbands, volatility.BBANDS),
    "ATR": Implementation(volatility.atr, volatility.ATR),
    "SUPERTREND": Implementation(volatility.supertrend, volatility.SUPERTREND),
    "DONCHIAN": Implementation(volatility.donchian, volatility.DONCHIAN),
    "ADX": Implementation(trend.adx, trend.ADX),
    "OBV": Implementation(volume.obv, volume.OBV),
    "VWAP": Implementation(volume.vwap, volume.VWAP),
    "HIGHEST": Implementation(ranges.highest, ranges.HIGHEST),
    "LOWEST": Implementation(ranges.lowest, ranges.LOWEST),
    "OPENING_RANGE": Implementation(ranges.opening_range, ranges.OPENING_RANGE),
}

_missing = set(INDICATORS) ^ set(IMPLEMENTATIONS)
if _missing:  # pragma: no cover - guarded by tests too
    raise RuntimeError(f"indicator registry and implementations differ: {sorted(_missing)}")


def output_names(name: str) -> tuple[str, ...]:
    return INDICATORS[name].outputs or ("value",)


def compute(
    name: str,
    bars: pd.DataFrame,
    params: Params,
    source: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Array]:
    """Vectorized: every output of ``name`` over the whole bar frame."""
    return IMPLEMENTATIONS[name].vectorized(bars, params, source or "close", ctx or Context())


def create(
    name: str, params: Params, source: str | None = None, ctx: Context | None = None
) -> Incremental:
    """Incremental: a fresh object to feed one bar at a time."""
    return IMPLEMENTATIONS[name].incremental(params, source or "close", ctx or Context())
