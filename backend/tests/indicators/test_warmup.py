"""Warm-up periods declared in the registry match the implementations."""

from __future__ import annotations

import numpy as np
import pytest

from app.indicators import Context, compute
from app.spec.indicators import INDICATORS
from tests.indicators.conftest import default_params, source_for, synthetic_bars

DAILY = synthetic_bars(300, seed=5, intraday=False)
SERIES_INDICATORS = [n for n, d in INDICATORS.items() if not d.intraday_only]


@pytest.mark.parametrize("name", SERIES_INDICATORS)
def test_first_complete_bar_matches_declared_warmup(name: str) -> None:
    params = default_params(name)
    out = compute(name, DAILY, params, source_for(name), Context())
    complete = np.all([~np.isnan(v) for v in out.values()], axis=0)
    first = int(np.flatnonzero(complete)[0])
    assert first + 1 == INDICATORS[name].warmup_bars(params)
    assert complete[first:].all(), "once warmed up, values stay defined on normal data"


@pytest.mark.parametrize("name", SERIES_INDICATORS)
def test_short_series_never_complete(name: str) -> None:
    """With one bar fewer than the warm-up, no bar has every output defined. (Some
    multi-output indicators publish part of their outputs earlier, e.g. the MACD line.)"""
    params = default_params(name)
    short = DAILY.iloc[: INDICATORS[name].warmup_bars(params) - 1]
    out = compute(name, short, params, source_for(name), Context())
    complete = np.all([~np.isnan(v) for v in out.values()], axis=0)
    assert not np.any(complete)


def test_warmup_formulas() -> None:
    assert INDICATORS["MACD"].warmup_bars({"fast": 12, "slow": 26, "signal": 9}) == 34
    assert INDICATORS["ADX"].warmup_bars({"period": 14}) == 28
    assert INDICATORS["STOCH"].warmup_bars({"k_period": 14, "k_smooth": 3, "d_period": 3}) == 18
