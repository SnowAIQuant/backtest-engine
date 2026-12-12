"""Holdout and walk-forward splitting: hand-checked cases plus properties over many inputs."""

from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.optimise.windows import (
    DAY,
    MIN_PERIOD_DAYS,
    Period,
    holdout_split,
    walk_forward_windows,
)

D = dt.date


def test_holdout_split_by_hand() -> None:
    # 2020-01-01 .. 2020-04-09 is 100 days; a 20% holdout is the last 20 days
    train, holdout = holdout_split(Period(D(2020, 1, 1), D(2020, 4, 9)), 20)
    assert train == Period(D(2020, 1, 1), D(2020, 3, 20))
    assert holdout == Period(D(2020, 3, 21), D(2020, 4, 9))
    assert train.days == 80 and holdout is not None and holdout.days == 20


def test_no_holdout() -> None:
    period = Period(D(2020, 1, 1), D(2020, 12, 31))
    assert holdout_split(period, 0) == (period, None)


def test_holdout_too_short() -> None:
    with pytest.raises(ValueError, match="shorter than"):
        holdout_split(Period(D(2020, 1, 1), D(2020, 2, 9)), 10)  # 40 days -> 4-day holdout


def test_rolling_windows_by_hand() -> None:
    # 400 days, 3 windows, 75% in sample: in-sample = 3 x out-of-sample
    # oos = 400 // (3 + 3) = 66, in-sample = 400 - 3 * 66 = 202
    period = Period(D(2020, 1, 1), D(2021, 2, 3))
    assert period.days == 400
    ws = walk_forward_windows(period, 3, 75)
    assert [w.out_of_sample.days for w in ws] == [66, 66, 66]
    assert [w.in_sample.days for w in ws] == [202, 202, 202]
    assert ws[0].in_sample == Period(D(2020, 1, 1), D(2020, 7, 20))
    assert ws[0].out_of_sample == Period(D(2020, 7, 21), D(2020, 9, 24))
    assert ws[1].in_sample.start == D(2020, 3, 7)  # rolled forward by one out-of-sample length
    assert ws[-1].out_of_sample.end == period.end


def test_anchored_windows_grow() -> None:
    period = Period(D(2020, 1, 1), D(2021, 2, 3))
    ws = walk_forward_windows(period, 3, 75, anchored=True)
    assert all(w.in_sample.start == period.start for w in ws)
    assert [w.in_sample.days for w in ws] == [202, 268, 334]


def test_too_many_windows() -> None:
    with pytest.raises(ValueError, match="fewer windows"):
        walk_forward_windows(Period(D(2020, 1, 1), D(2020, 6, 30)), 10, 80)


@given(
    days=st.integers(min_value=60, max_value=6000),
    windows=st.integers(min_value=1, max_value=12),
    in_sample=st.integers(min_value=10, max_value=90),
    anchored=st.booleans(),
    holdout=st.sampled_from([0, 10, 20, 30]),
)
def test_window_properties(
    days: int, windows: int, in_sample: int, anchored: bool, holdout: int
) -> None:
    full = Period(D(2015, 1, 1), D(2015, 1, 1) + dt.timedelta(days=days - 1))
    try:
        optimise, held = holdout_split(full, holdout)
        ws = walk_forward_windows(optimise, windows, in_sample, anchored)
    except ValueError:
        return  # too short for this configuration: rejected, never silently wrong
    assert len(ws) == windows
    for i, w in enumerate(ws):
        # in-sample strictly before its own out-of-sample, with no gap
        assert w.in_sample.end + DAY == w.out_of_sample.start
        assert w.in_sample.start >= optimise.start
        assert min(w.in_sample.days, w.out_of_sample.days) >= MIN_PERIOD_DAYS
        if i:
            # out-of-sample periods tile forward without overlap
            assert ws[i - 1].out_of_sample.end + DAY == w.out_of_sample.start
    # they end exactly where the optimisation period ends ...
    assert ws[-1].out_of_sample.end == optimise.end
    # ... which is before the holdout
    if held is not None:
        assert optimise.end + DAY == held.start and held.end == full.end
        assert all(w.out_of_sample.end < held.start for w in ws)
