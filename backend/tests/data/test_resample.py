import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.data.calendar import IST
from app.data.resample import can_resample, resample_bars
from tests.data.conftest import flat_bars, ist, make_bars


def test_5m_to_15m_hand_checked() -> None:
    bars = make_bars(
        [
            ("2024-03-26 09:15", 100, 102, 99, 101, 10),
            ("2024-03-26 09:20", 101, 105, 100, 104, 20),
            ("2024-03-26 09:25", 104, 104, 97, 98, 30),
            ("2024-03-26 09:30", 98, 99, 96, 97, 40),
        ]
    )
    out = resample_bars(bars, "5m", "15m")
    assert list(out["ts"]) == [ist("2024-03-26 09:15"), ist("2024-03-26 09:30")]
    first = out.iloc[0]
    assert (first.open, first.high, first.low, first.close, first.volume) == (100, 105, 97, 98, 60)
    second = out.iloc[1]
    assert (second.open, second.close, second.volume) == (98, 97, 40)


def test_hourly_buckets_anchor_at_0915_and_last_is_short() -> None:
    bars = flat_bars("2024-03-26 09:15", 75, 5)  # a full 5m session
    out = resample_bars(bars, "5m", "1h")
    local = [t.tz_convert(IST).strftime("%H:%M") for t in out["ts"]]
    assert local == ["09:15", "10:15", "11:15", "12:15", "13:15", "14:15", "15:15"]
    assert out["volume"].tolist() == [120.0] * 6 + [30.0]  # last bucket: 15:15-15:30, 3 bars


def test_no_bleeding_across_days() -> None:
    day1 = flat_bars("2024-03-26 15:00", 6, 5, price=100)  # 15:00 .. 15:25
    day2 = flat_bars("2024-03-27 09:15", 3, 5, price=200)
    out = resample_bars(pd.concat([day1, day2], ignore_index=True), "5m", "1h")
    assert [t.tz_convert(IST).strftime("%m-%d %H:%M") for t in out["ts"]] == [
        "03-26 14:15",
        "03-26 15:15",
        "03-27 09:15",
    ]
    assert out.iloc[2]["open"] == 200  # day 2 opens fresh, not with day 1's bars


def test_daily_from_intraday() -> None:
    day1 = flat_bars("2024-03-26 09:15", 75, 5, price=100)
    day2 = flat_bars("2024-03-27 09:15", 75, 5, price=500)
    out = resample_bars(pd.concat([day1, day2], ignore_index=True), "5m", "1d")
    assert list(out["ts"]) == [ist("2024-03-26 09:15"), ist("2024-03-27 09:15")]
    assert out.iloc[0]["open"] == 100 and out.iloc[0]["close"] == 100 + 74 + 0.5
    assert out.iloc[1]["low"] == 499 and out.iloc[1]["volume"] == 750


@pytest.mark.parametrize(
    ("source", "target"), [("5m", "3m"), ("5m", "5m"), ("1d", "1h"), ("15m", "1m")]
)
def test_invalid_pairs(source: str, target: str) -> None:
    assert not can_resample(source, target)
    with pytest.raises(ValueError, match="cannot build"):
        resample_bars(flat_bars("2024-03-26 09:15", 3, 5), source, target)


def test_rejects_bars_outside_session() -> None:
    bars = flat_bars("2024-03-26 15:25", 2, 5)  # second bar is 15:30, after the close
    with pytest.raises(ValueError, match="outside the 09:15-15:30"):
        resample_bars(bars, "5m", "15m")


def test_rejects_misaligned_bars() -> None:
    bars = flat_bars("2024-03-26 09:17", 3, 5)
    with pytest.raises(ValueError, match="not on the 5m grid"):
        resample_bars(bars, "5m", "15m")


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.integers(0, 374), min_size=1, max_size=120, unique=True),
    st.sampled_from(["3m", "5m", "15m", "30m", "1h", "1d"]),
)
def test_resample_invariants(minutes: list[int], target: str) -> None:
    rows = []
    for i, m in enumerate(sorted(minutes)):
        ts = ist("2024-03-26 09:15") + pd.Timedelta(minutes=m)
        rows.append((ts, 100.0 + i, 101.0 + i + (m % 7), 99.0 - (m % 5), 100.5 + i, float(m + 1)))
    bars = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    out = resample_bars(bars, "1m", target)
    assert out["volume"].sum() == bars["volume"].sum()
    assert out["high"].max() == bars["high"].max()
    assert out["low"].min() == bars["low"].min()
    assert out.iloc[0]["open"] == bars.iloc[0]["open"]
    assert out.iloc[-1]["close"] == bars.iloc[-1]["close"]
    assert out["ts"].is_monotonic_increasing
    assert (out["ts"].dt.tz_convert(IST).dt.date == pd.Timestamp("2024-03-26").date()).all()
