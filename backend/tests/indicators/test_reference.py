"""Vectorized results checked against TA-Lib (dev-only dependency)."""

from __future__ import annotations

import numpy as np
import pytest
import talib
from talib._ta_lib import MA_Type

from app.indicators import Context, compute
from tests.indicators.conftest import synthetic_bars

DF = synthetic_bars(800, seed=11, intraday=False)
H, L, C, V = (DF[c].to_numpy() for c in ("high", "low", "close", "volume"))
CTX = Context()


def same(ours: np.ndarray, ref: np.ndarray, *, first_valid_too: bool = True) -> None:
    both = ~np.isnan(ours) & ~np.isnan(ref)
    assert both.sum() > 100
    np.testing.assert_allclose(ours[both], ref[both], rtol=1e-9, atol=1e-8)
    if first_valid_too:
        assert np.flatnonzero(~np.isnan(ours))[0] == np.flatnonzero(~np.isnan(ref))[0]


@pytest.mark.parametrize("period", [1, 2, 5, 14, 50])
def test_moving_averages(period: int) -> None:
    p = {"period": period}
    same(compute("SMA", DF, p, "close", CTX)["value"], talib.SMA(C, period))
    same(compute("EMA", DF, p, "close", CTX)["value"], talib.EMA(C, period))
    same(compute("WMA", DF, p, "close", CTX)["value"], talib.WMA(C, period))
    if period > 1:  # TA-Lib's MAX/MIN need period >= 2
        same(compute("HIGHEST", DF, p, "high", CTX)["value"], talib.MAX(H, period))
        same(compute("LOWEST", DF, p, "low", CTX)["value"], talib.MIN(L, period))
    same(compute("PCT_CHANGE", DF, p, "close", CTX)["value"], talib.ROC(C, period))


@pytest.mark.parametrize("period", [2, 7, 14, 30])
def test_rsi_atr_adx(period: int) -> None:
    p = {"period": period}
    same(compute("RSI", DF, p, "close", CTX)["value"], talib.RSI(C, period))
    same(compute("ATR", DF, p, None, CTX)["value"], talib.ATR(H, L, C, period))
    out = compute("ADX", DF, p, None, CTX)
    same(out["adx"], talib.ADX(H, L, C, period))
    same(out["plus_di"], talib.PLUS_DI(H, L, C, period))
    same(out["minus_di"], talib.MINUS_DI(H, L, C, period))


@pytest.mark.parametrize(("fast", "slow", "signal"), [(12, 26, 9), (5, 35, 5), (3, 10, 16)])
def test_macd(fast: int, slow: int, signal: int) -> None:
    out = compute("MACD", DF, {"fast": fast, "slow": slow, "signal": signal}, "close", CTX)
    line, sig, hist = talib.MACD(C, fast, slow, signal)
    # TA-Lib hides the MACD line until the signal exists; we publish it from bar `slow`.
    same(out["macd"], line, first_valid_too=False)
    same(out["signal"], sig)
    same(out["histogram"], hist)
    assert np.flatnonzero(~np.isnan(out["macd"]))[0] == slow - 1


@pytest.mark.parametrize(("period", "k"), [(20, 2.0), (10, 1.5), (5, 3.0)])
def test_bbands(period: int, k: float) -> None:
    out = compute("BBANDS", DF, {"period": period, "std_dev": k}, "close", CTX)
    upper, middle, lower = talib.BBANDS(C, period, k, k, MA_Type.SMA)
    same(out["upper"], upper)
    same(out["middle"], middle)
    same(out["lower"], lower)


@pytest.mark.parametrize(("kp", "ks", "dp"), [(14, 3, 3), (5, 1, 1), (9, 3, 5)])
def test_stoch(kp: int, ks: int, dp: int) -> None:
    out = compute("STOCH", DF, {"k_period": kp, "k_smooth": ks, "d_period": dp}, None, CTX)
    k, d = talib.STOCH(H, L, C, kp, ks, MA_Type.SMA, dp, MA_Type.SMA)
    same(out["k"], k, first_valid_too=False)  # TA-Lib hides %K until %D exists
    same(out["d"], d)


def test_donchian_and_obv() -> None:
    out = compute("DONCHIAN", DF, {"period": 20}, None, CTX)
    same(out["upper"], talib.MAX(H, 20))
    same(out["lower"], talib.MIN(L, 20))
    np.testing.assert_allclose(out["middle"][19:], (talib.MAX(H, 20) + talib.MIN(L, 20))[19:] / 2)
    same(compute("OBV", DF, {}, None, CTX)["value"], talib.OBV(C, V))
