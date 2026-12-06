"""Data quality checks for bar frames, and a human-readable report."""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

from app.data.calendar import IST, SESSION_MINUTES, SESSION_OPEN, TradingCalendar
from app.data.types import PRICE_COLUMNS, CorporateAction
from app.spec.base import TIMEFRAME_MINUTES

Severity = Literal["error", "warning"]

LARGE_MOVE = 0.30
"""Close-to-close move above which an unexplained jump is flagged (NSE bands are <= 20%)."""

MAX_EXAMPLES = 5


@dataclass(frozen=True)
class Issue:
    check: str
    severity: Severity
    detail: str


@dataclass
class QualityReport:
    instrument: str
    timeframe: str
    rows: int
    first: pd.Timestamp | None
    last: pd.Timestamp | None
    issues: list[Issue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    def counts(self) -> Counter[str]:
        return Counter(i.check for i in self.issues)

    def render(self) -> str:
        span = (
            f"{self.first.tz_convert(IST):%Y-%m-%d %H:%M} .. "
            f"{self.last.tz_convert(IST):%Y-%m-%d %H:%M} IST"
            if self.first is not None and self.last is not None
            else "no data"
        )
        lines = [f"{self.instrument} {self.timeframe}: {self.rows} bars, {span}"]
        if not self.issues:
            lines.append("  OK: no issues found")
        by_check: dict[str, list[Issue]] = {}
        for issue in self.issues:
            by_check.setdefault(issue.check, []).append(issue)
        for check, issues in by_check.items():
            lines.append(f"  [{issues[0].severity.upper()}] {check}: {len(issues)}")
            for issue in issues[:MAX_EXAMPLES]:
                lines.append(f"      - {issue.detail}")
            if len(issues) > MAX_EXAMPLES:
                lines.append(f"      ... and {len(issues) - MAX_EXAMPLES} more")
        lines.extend(f"  note: {n}" for n in self.notes)
        return "\n".join(lines)


def _fmt(ts: pd.Timestamp, timeframe: str) -> str:
    local = ts.tz_convert(IST)
    return f"{local:%Y-%m-%d}" if timeframe == "1d" else f"{local:%Y-%m-%d %H:%M}"


def check_bars(
    bars: pd.DataFrame,
    *,
    instrument: str,
    timeframe: str,
    calendar: TradingCalendar,
    actions: Iterable[CorporateAction] = (),
) -> QualityReport:
    """Run every check on a raw bar frame (columns as in ``BAR_COLUMNS``)."""
    report = QualityReport(
        instrument,
        timeframe,
        len(bars),
        bars["ts"].min() if len(bars) else None,
        bars["ts"].max() if len(bars) else None,
    )
    if bars.empty:
        report.issues.append(Issue("no_data", "warning", "no bars"))
        return report
    add = report.issues.append

    if not bars["ts"].is_monotonic_increasing:
        add(Issue("unsorted", "error", "bars are not in time order"))

    for ts in bars.loc[bars["ts"].duplicated(), "ts"]:
        add(Issue("duplicate", "error", f"{_fmt(ts, timeframe)} appears more than once"))

    nonpositive = (bars[PRICE_COLUMNS] <= 0).any(axis=1) | bars[PRICE_COLUMNS].isna().any(axis=1)
    for _, row in bars[nonpositive].iterrows():
        add(
            Issue(
                "non_positive_price",
                "error",
                f"{_fmt(row['ts'], timeframe)}: zero, negative or missing price",
            )
        )

    for _, row in bars[bars["high"] < bars["low"]].iterrows():
        add(
            Issue(
                "high_below_low",
                "error",
                f"{_fmt(row['ts'], timeframe)}: high {row['high']} < low {row['low']}",
            )
        )

    body_hi = bars[["open", "close"]].max(axis=1)
    body_lo = bars[["open", "close"]].min(axis=1)
    bad_range = ((bars["high"] < body_hi) | (bars["low"] > body_lo)) & (bars["high"] >= bars["low"])
    for _, row in bars[bad_range].iterrows():
        add(
            Issue(
                "ohlc_inconsistent",
                "error",
                f"{_fmt(row['ts'], timeframe)}: open/close outside high-low range",
            )
        )

    for _, row in bars[bars["volume"] < 0].iterrows():
        add(
            Issue(
                "negative_volume", "error", f"{_fmt(row['ts'], timeframe)}: volume {row['volume']}"
            )
        )

    _check_calendar(bars, timeframe, calendar, report)
    _check_jumps(bars, timeframe, actions, report)
    return report


def _check_calendar(
    bars: pd.DataFrame, timeframe: str, calendar: TradingCalendar, report: QualityReport
) -> None:
    add = report.issues.append
    local = bars["ts"].dt.tz_convert(IST)
    dates = local.dt.date
    minute = local.dt.hour * 60 + local.dt.minute - (SESSION_OPEN.hour * 60 + SESSION_OPEN.minute)

    # Bars on days the calendar says are closed.
    for day in sorted(set(dates)):
        if not calendar.is_trading_day(day):
            add(
                Issue(
                    "non_trading_day",
                    "warning",
                    f"{day} ({day:%a}) has bars but is not a trading day in the calendar",
                )
            )

    # Bar timestamps off the expected grid.
    if timeframe == "1d":
        off = minute != 0
    else:
        off = (
            (minute < 0)
            | (minute >= SESSION_MINUTES)
            | (minute % TIMEFRAME_MINUTES[timeframe] != 0)
        )
    for ts in bars.loc[off, "ts"]:
        add(
            Issue(
                "off_session_grid",
                "error",
                f"{ts.tz_convert(IST):%Y-%m-%d %H:%M} IST is not a {timeframe} bar start "
                "in the 09:15-15:30 session",
            )
        )

    # Gaps: expected bars that are missing.
    first_day, last_day = min(dates), max(dates)
    present = set(bars["ts"])
    missing: list[pd.Timestamp] = []
    for day in calendar.trading_days(first_day, last_day):
        for start in calendar.bar_starts(day, timeframe):
            ts = pd.Timestamp(start)
            if ts not in present:
                missing.append(ts)
    for start, end in _runs(missing, timeframe, calendar):
        span = (
            _fmt(start, timeframe)
            if start == end
            else f"{_fmt(start, timeframe)} .. {_fmt(end, timeframe)}"
        )
        add(Issue("gap", "warning", f"missing {span}"))
    if not calendar.covers(first_day, last_day):
        report.notes.append(
            "the holiday calendar does not fully cover this range; gaps outside its coverage "
            f"({calendar.coverage}) may be unlisted holidays"
        )


def _runs(
    missing: list[pd.Timestamp], timeframe: str, calendar: TradingCalendar
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Group missing bar starts into runs of consecutive expected bars."""
    if not missing:
        return []
    runs: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    start = prev = missing[0]
    step = dt.timedelta(minutes=TIMEFRAME_MINUTES[timeframe])
    for ts in missing[1:]:
        if timeframe == "1d":
            between = calendar.trading_days(prev.tz_convert(IST).date(), ts.tz_convert(IST).date())
            consecutive = len(between) == 2
        else:
            consecutive = ts - prev == step
        if not consecutive:
            runs.append((start, prev))
            start = ts
        prev = ts
    runs.append((start, prev))
    return runs


def _check_jumps(
    bars: pd.DataFrame, timeframe: str, actions: Iterable[CorporateAction], report: QualityReport
) -> None:
    explained = {a.ex_date for a in actions if a.kind != "dividend"}
    closes = bars["close"]
    change = closes / closes.shift(1) - 1
    stamps = list(pd.DatetimeIndex(bars["ts"]))
    for idx in bars.index[change.abs() > LARGE_MOVE]:
        ts = stamps[idx]
        if ts.tz_convert(IST).date() in explained:
            continue
        report.issues.append(
            Issue(
                "large_move",
                "warning",
                f"{_fmt(ts, timeframe)}: close moved {change[idx]:+.0%} "
                "with no split/bonus recorded",
            )
        )
