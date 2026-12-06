import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.data.handler import DataHandler
from tests.data.conftest import daily, flat_bars, ist


def test_bars_come_out_in_time_then_instrument_order() -> None:
    a = flat_bars("2024-03-26 09:15", 3, 5, price=100)
    b = flat_bars("2024-03-26 09:20", 2, 5, price=200)
    handler = DataHandler({"NSE:B": b, "NSE:A": a})
    seen = [(bar.ts.strftime("%H:%M"), bar.instrument) for bar in handler.stream()]
    assert seen == [
        ("03:45", "NSE:A"),
        ("03:50", "NSE:A"),
        ("03:50", "NSE:B"),
        ("03:55", "NSE:A"),
        ("03:55", "NSE:B"),
    ]


def test_history_never_includes_future_bars() -> None:
    a = flat_bars("2024-03-26 09:15", 5, 5, price=100)
    b = flat_bars("2024-03-26 09:15", 5, 5, price=200)
    handler = DataHandler({"NSE:A": a, "NSE:B": b})
    stream = handler.stream()
    first = next(stream)
    assert first.instrument == "NSE:A"
    assert handler.history("NSE:A", "close").tolist() == [100.5]
    # B's bar at the same timestamp has not been emitted yet, so it is not visible.
    assert handler.history("NSE:B", "close").size == 0
    assert handler.latest("NSE:B") is None
    next(stream)
    assert handler.history("NSE:B", "close").tolist() == [200.5]
    assert handler.history("NSE:A", "close", 10).tolist() == [100.5]  # asking for more is safe


def test_history_is_read_only() -> None:
    handler = DataHandler({"NSE:A": daily(["2024-03-26", "2024-03-27"])})
    next(handler.stream())
    arr = handler.history("NSE:A", "close")
    with pytest.raises(ValueError):
        arr[0] = 1.0


def test_restart_resets_state() -> None:
    handler = DataHandler({"NSE:A": daily(["2024-03-26", "2024-03-27"])})
    assert len(list(handler.stream())) == 2
    next(handler.stream())
    assert handler.bars_seen("NSE:A") == 1


def test_rejects_unsorted_or_duplicate_timestamps() -> None:
    bars = daily(["2024-03-27", "2024-03-26"])
    with pytest.raises(ValueError, match="strictly increasing"):
        DataHandler({"NSE:A": bars})


@settings(max_examples=50, deadline=None)
@given(
    st.lists(
        st.lists(st.integers(0, 200), min_size=1, max_size=30, unique=True), min_size=1, max_size=4
    )
)
def test_no_lookahead_property(offsets_per_instrument: list[list[int]]) -> None:
    frames = {}
    base = ist("2024-03-26 09:15")
    for i, offsets in enumerate(offsets_per_instrument):
        ts = [base + pd.Timedelta(minutes=m) for m in sorted(offsets)]
        frames[f"NSE:S{i}"] = pd.DataFrame(
            {"ts": ts, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}
        )
    handler = DataHandler(frames)
    emitted = 0
    last = None
    for bar in handler.stream():
        emitted += 1
        now = np.datetime64(bar.ts.replace(tzinfo=None), "ns")
        assert last is None or now >= last
        last = now
        for key in handler.instruments:
            assert (handler.history_ts(key) <= now).all()
        assert sum(handler.bars_seen(k) for k in handler.instruments) == emitted
    assert emitted == sum(len(o) for o in offsets_per_instrument)
