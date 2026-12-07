"""Small cases whose expected values are worked out by hand."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from app.indicators import Context, compute
from tests.data.conftest import make_bars

CTX = Context()


def closes(values: list[float]) -> pd.DataFrame:
    days = [f"2024-03-{d:02d}" for d in range(4, 4 + len(values))]
    return make_bars([(f"{d} 09:15", v, v, v, v, 100) for d, v in zip(days, values, strict=True)])


def vals(arr: np.ndarray) -> list[float | None]:
    return [None if math.isnan(x) else round(float(x), 6) for x in arr]


def test_sma_ema_wma() -> None:
    df = closes([1, 2, 3, 4, 5])
    assert vals(compute("SMA", df, {"period": 3}, "close")["value"]) == [None, None, 2, 3, 4]
    # EMA(3): seed = mean(1,2,3) = 2, alpha = 0.5 -> 3, 4.
    assert vals(compute("EMA", df, {"period": 3}, "close")["value"]) == [None, None, 2, 3, 4]
    # WMA(3) at bar 3: (1*1 + 2*2 + 3*3) / 6 = 14/6.
    assert vals(compute("WMA", df, {"period": 3}, "close")["value"])[2] == round(14 / 6, 6)


def test_rsi_by_hand() -> None:
    # Changes: +2, -1, +2, -1. RSI(2): first avg gain = (2+0)/2 = 1, loss = (0+1)/2 = 0.5
    # -> 100 * 1/1.5 = 66.67; next: gain = (1*1+2)/2 = 1.5, loss = (0.5*1+0)/2 = 0.25 -> 85.71
    df = closes([10, 12, 11, 13, 12])
    assert vals(compute("RSI", df, {"period": 2}, "close")["value"]) == [
        None,
        None,
        66.666667,
        85.714286,
        54.545455,
    ]


def test_rsi_flat_is_undefined() -> None:
    assert np.isnan(compute("RSI", closes([5] * 10), {"period": 3}, "close")["value"]).all()


def test_pct_change_and_extremes() -> None:
    df = closes([100, 110, 99, 120])
    assert vals(compute("PCT_CHANGE", df, {"period": 1}, "close")["value"]) == [
        None,
        10.0,
        -10.0,
        21.212121,
    ]
    assert vals(compute("HIGHEST", df, {"period": 2}, "close")["value"]) == [None, 110, 110, 120]
    assert vals(compute("LOWEST", df, {"period": 3}, "close")["value"]) == [None, None, 99, 99]


def test_atr_by_hand() -> None:
    df = make_bars(
        [
            ("2024-03-04 09:15", 10, 12, 9, 11, 1),
            ("2024-03-05 09:15", 11, 13, 10, 12, 1),  # TR = max(3, 2, 1) = 3
            ("2024-03-06 09:15", 12, 12, 8, 9, 1),  # TR = max(4, 0, 4) = 4
            ("2024-03-07 09:15", 9, 15, 9, 14, 1),  # TR = max(6, 6, 0) = 6
        ]
    )
    # ATR(2): first = (3+4)/2 = 3.5, next = (3.5*1 + 6)/2 = 4.75
    assert vals(compute("ATR", df, {"period": 2}, None)["value"]) == [None, None, 3.5, 4.75]


def test_obv_by_hand() -> None:
    df = make_bars(
        [
            ("2024-03-04 09:15", 10, 10, 10, 10, 100),
            ("2024-03-05 09:15", 11, 11, 11, 11, 50),
            ("2024-03-06 09:15", 9, 9, 9, 9, 30),
            ("2024-03-07 09:15", 9, 9, 9, 9, 70),
        ]
    )
    assert vals(compute("OBV", df, {}, None)["value"]) == [100, 150, 120, 120]


def test_stoch_flat_range_is_undefined() -> None:
    out = compute("STOCH", closes([7] * 10), {"k_period": 3, "k_smooth": 1, "d_period": 1}, None)
    assert np.isnan(out["k"]).all()


def test_vwap_resets_each_session_and_skips_zero_volume() -> None:
    df = make_bars(
        [
            ("2024-03-04 09:15", 10, 12, 8, 10, 100),  # typical 10
            ("2024-03-04 09:20", 10, 22, 18, 20, 300),  # typical 20 -> (1000+6000)/400 = 17.5
            ("2024-03-05 09:15", 30, 33, 27, 30, 50),  # new day: 30
            ("2024-03-05 09:20", 30, 30, 30, 30, 0),  # no volume: unchanged 30
        ]
    )
    assert vals(compute("VWAP", df, {}, None)["value"]) == [10, 17.5, 30, 30]
    index_like = df.assign(volume=0.0)
    assert np.isnan(compute("VWAP", index_like, {}, None)["value"]).all()


def test_opening_range_15_minutes_on_5m_bars() -> None:
    df = make_bars(
        [
            ("2024-03-04 09:15", 100, 101, 99, 100, 1),
            ("2024-03-04 09:20", 100, 104, 100, 103, 1),
            ("2024-03-04 09:25", 103, 103, 98, 99, 1),  # range completes at this bar's close
            ("2024-03-04 09:30", 99, 110, 99, 109, 1),  # outside the range: not included
            ("2024-03-05 09:15", 200, 201, 199, 200, 1),  # new day resets
        ]
    )
    out = compute("OPENING_RANGE", df, {"minutes": 15}, None, Context(timeframe_minutes=5))
    assert vals(out["high"]) == [None, None, 104, 104, None]
    assert vals(out["low"]) == [None, None, 98, 98, None]
    # With 15m bars the first bar is the whole range.
    out15 = compute(
        "OPENING_RANGE",
        df.iloc[[0, 3]].reset_index(drop=True),
        {"minutes": 15},
        None,
        Context(timeframe_minutes=15),
    )
    assert vals(out15["high"]) == [101, 101]


def test_supertrend_direction_flips_on_a_crash() -> None:
    up = [100 + i for i in range(15)]
    down = [114 - 6 * i for i in range(1, 8)]
    rows = [(f"2024-01-{i + 1:02d} 09:15", c, c + 1, c - 1, c, 1) for i, c in enumerate(up + down)]
    df = make_bars(rows)
    out = compute("SUPERTREND", df, {"period": 3, "multiplier": 1.0}, None)
    direction = out["direction"]
    assert np.isnan(direction[:3]).all()
    # First value at bar 4: ATR(3) of a steady 1-point trend with 2-point bars = 2,
    # hl2 = 103 -> lower band 103 - 1*2 = 101, trend starts up.
    assert out["value"][3] == pytest.approx(101.0)
    assert (direction[3:15] == 1).all()
    assert direction[-1] == -1
    assert out["value"][-1] > df["close"].iloc[-1]  # in a downtrend the line sits above price
