"""DataHandler: feeds bars to the engine one at a time and never exposes future bars.

Bars from all instruments are emitted in (timestamp, instrument) order. History queries
only ever see bars that have already been emitted, so a strategy evaluated on bar t cannot
read bar t+1, nor another instrument's bar at the same timestamp that has not been emitted
yet. History arrays are read-only views.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Literal

import numpy as np
import pandas as pd

from app.data.types import BAR_COLUMNS, Bar

Field = Literal["open", "high", "low", "close", "volume"]
_FIELDS: tuple[Field, ...] = ("open", "high", "low", "close", "volume")


class DataHandler:
    def __init__(self, frames: Mapping[str, pd.DataFrame]) -> None:
        self._keys = sorted(frames)
        self._ts: dict[str, np.ndarray] = {}
        self._cols: dict[str, dict[Field, np.ndarray]] = {}
        order_ts: list[np.ndarray] = []
        order_key: list[np.ndarray] = []
        order_row: list[np.ndarray] = []
        for k_idx, key in enumerate(self._keys):
            df = frames[key]
            missing = [c for c in BAR_COLUMNS if c not in df.columns]
            if missing:
                raise ValueError(f"{key}: missing columns {missing}")
            ts = df["ts"].dt.tz_convert("UTC").to_numpy(dtype="datetime64[ns]")
            if len(ts) > 1 and not (np.diff(ts.astype("int64")) > 0).all():
                raise ValueError(f"{key}: timestamps must be strictly increasing")
            self._ts[key] = _readonly(ts)
            self._cols[key] = {
                f: _readonly(df[f].to_numpy(dtype="float64", copy=True)) for f in _FIELDS
            }
            order_ts.append(ts.astype("int64"))
            order_key.append(np.full(len(ts), k_idx))
            order_row.append(np.arange(len(ts)))
        all_ts = np.concatenate(order_ts) if order_ts else np.array([], dtype="int64")
        all_key = np.concatenate(order_key) if order_key else np.array([], dtype="int64")
        all_row = np.concatenate(order_row) if order_row else np.array([], dtype="int64")
        order = np.lexsort((all_key, all_ts))
        self._order_key = all_key[order]
        self._order_row = all_row[order]
        self._seen: dict[str, int] = dict.fromkeys(self._keys, 0)
        self._now: pd.Timestamp | None = None

    @property
    def instruments(self) -> list[str]:
        return list(self._keys)

    @property
    def current_time(self) -> pd.Timestamp | None:
        """Timestamp of the most recently emitted bar (UTC)."""
        return self._now

    def __len__(self) -> int:
        return len(self._order_key)

    def stream(self) -> Iterator[Bar]:
        """Emit every bar in time order. Restarting the stream resets history."""
        self._seen = dict.fromkeys(self._keys, 0)
        self._now = None
        for k_idx, row in zip(self._order_key, self._order_row, strict=True):
            key = self._keys[int(k_idx)]
            self._seen[key] = int(row) + 1
            bar = self._bar(key, int(row))
            self._now = pd.Timestamp(bar.ts)
            yield bar

    def bars_seen(self, instrument: str) -> int:
        return self._seen[instrument]

    def latest(self, instrument: str) -> Bar | None:
        n = self._seen[instrument]
        return self._bar(instrument, n - 1) if n else None

    def history(self, instrument: str, field: Field, n: int | None = None) -> np.ndarray:
        """The last ``n`` emitted values of ``field`` (all emitted values if ``n`` is None),
        oldest first. Never includes bars that have not been emitted."""
        if n is not None and n < 0:
            raise ValueError("n must be >= 0")
        seen = self._seen[instrument]
        start = 0 if n is None else max(0, seen - n)
        return self._cols[instrument][field][start:seen]

    def history_ts(self, instrument: str, n: int | None = None) -> np.ndarray:
        seen = self._seen[instrument]
        start = 0 if n is None else max(0, seen - n)
        return self._ts[instrument][start:seen]

    def _bar(self, key: str, row: int) -> Bar:
        cols = self._cols[key]
        return Bar(
            instrument=key,
            ts=pd.Timestamp(self._ts[key][row], tz="UTC").to_pydatetime(),
            open=float(cols["open"][row]),
            high=float(cols["high"][row]),
            low=float(cols["low"][row]),
            close=float(cols["close"][row]),
            volume=float(cols["volume"][row]),
        )


def _readonly(arr: np.ndarray) -> np.ndarray:
    arr.setflags(write=False)
    return arr
