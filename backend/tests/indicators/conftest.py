"""Synthetic market data and helpers for indicator tests (deterministic, no network)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.data.calendar import IST
from app.data.types import Bar
from app.indicators import Context, compute, create, output_names
from app.spec.indicators import INDICATORS


def synthetic_bars(n: int = 600, seed: int = 7, intraday: bool = True) -> pd.DataFrame:
    """Random-walk OHLCV. Intraday: 5m bars, 75 per session over consecutive days.
    Daily: one bar per day at 09:15 IST."""
    if n == 0:
        return synthetic_bars(1, seed, intraday).iloc[:0].reset_index(drop=True)
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    open_ = np.concatenate([[close[0]], close[:-1]]) * (1 + rng.normal(0, 0.001, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.002, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.002, n)))
    volume = rng.integers(1_000, 50_000, n).astype(float)
    if intraday:
        day = np.arange(n) // 75
        minute = (np.arange(n) % 75) * 5
        ts = [
            pd.Timestamp("2024-01-01 09:15", tz=IST) + pd.Timedelta(days=int(d), minutes=int(m))
            for d, m in zip(day, minute, strict=True)
        ]
    else:
        ts = [pd.Timestamp("2020-01-01 09:15", tz=IST) + pd.Timedelta(days=i) for i in range(n)]
    return pd.DataFrame(
        {
            "ts": pd.DatetimeIndex(ts).tz_convert("UTC"),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }
    )


def to_bars(df: pd.DataFrame) -> list[Bar]:
    ts = [t.to_pydatetime() for t in pd.DatetimeIndex(df["ts"])]
    cols = [df[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close", "volume")]
    return [Bar("NSE:TEST", ts[i], *(float(c[i]) for c in cols)) for i in range(len(df))]


def run_incremental(
    name: str, df: pd.DataFrame, params: dict[str, Any], source: str | None, ctx: Context
) -> dict[str, np.ndarray]:
    ind = create(name, params, source, ctx)
    rows = [ind.update(b) for b in to_bars(df)]
    names = output_names(name)
    assert ind.outputs == names
    arr = np.array(rows, dtype=float).reshape(len(rows), len(names))
    return {k: arr[:, i] for i, k in enumerate(names)}


def run_vectorized(
    name: str, df: pd.DataFrame, params: dict[str, Any], source: str | None, ctx: Context
) -> dict[str, np.ndarray]:
    out = compute(name, df, params, source, ctx)
    assert tuple(out) == output_names(name)
    return out


def default_params(name: str) -> dict[str, Any]:
    return {k: p.default for k, p in INDICATORS[name].params.items()}


def source_for(name: str) -> str | None:
    return "close" if INDICATORS[name].uses_source else None
