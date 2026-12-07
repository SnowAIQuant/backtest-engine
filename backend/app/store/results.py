"""Turning a BacktestResult + Metrics into the stored (JSON-safe) payload."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
from typing import Any

import pandas as pd

from app.data.calendar import IST
from app.engine.models import FILL_MODE_LABELS, BacktestResult
from app.metrics import Metrics
from app.metrics.benchmark import benchmark_equity
from app.metrics.periods import MONTHS


def clean(value: Any) -> Any:
    """Recursively make a value JSON-safe: NaN/inf -> None, dates -> ISO strings,
    timedeltas -> seconds, numpy scalars -> Python numbers."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    if isinstance(value, dt.timedelta):
        return value.total_seconds()
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if hasattr(value, "item") and not isinstance(value, str | bytes):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def metrics_payload(result: BacktestResult, m: Metrics) -> dict[str, Any]:
    scalars = {
        f.name: getattr(m, f.name)
        for f in dataclasses.fields(m)
        if not isinstance(getattr(m, f.name), pd.Series | pd.DataFrame)
    }
    out: dict[str, Any] = clean(
        {
            k: dataclasses.asdict(v) if dataclasses.is_dataclass(v) else v  # type: ignore[arg-type]
            for k, v in scalars.items()
        }
    )
    table = m.monthly_returns
    out["monthly_returns"] = {
        "years": [int(y) for y in table.index],
        "months": MONTHS,
        "values": clean(table[MONTHS].to_numpy().tolist()) if len(table) else [],
        "year_totals": clean(table["Year"].tolist()) if len(table) else [],
    }
    out["strategy"] = result.strategy
    out["fill_mode"] = result.fill_mode
    out["fill_mode_label"] = FILL_MODE_LABELS[result.fill_mode]
    out["warmup_bars"] = result.warmup_bars
    out["warnings"] = list(result.warnings)
    out["exit_reasons"] = (
        pd.Series([t.exit_reason for t in result.trades]).value_counts().to_dict()
        if result.trades
        else {}
    )
    return out


def summary_payload(m: Metrics) -> dict[str, Any]:
    """Headline numbers shown in lists."""
    out: dict[str, Any] = clean(
        {
            "total_return": m.total_return,
            "cagr": m.cagr,
            "sharpe": m.sharpe,
            "max_drawdown_pct": m.drawdown.max_drawdown_pct,
            "win_rate": m.trades.win_rate,
            "trades": m.trades.count,
            "final_equity": m.final_equity,
        }
    )
    return out


def _epoch(ts: pd.Series) -> list[int]:
    return [int(t.value // 1_000_000_000) for t in pd.to_datetime(ts, utc=True)]


def equity_payload(
    result: BacktestResult, m: Metrics, benchmark_bars: pd.DataFrame | None
) -> dict[str, Any]:
    """Per-bar curve (epoch seconds) and the daily series used for charts."""
    curve = result.equity_curve
    daily = m.equity
    bench: list[float | None] | None = None
    if benchmark_bars is not None and m.benchmark is not None and len(daily) > 1:
        bench = clean(benchmark_equity(benchmark_bars, daily).tolist())
    return {
        "bars": {
            "ts": _epoch(curve["ts"]) if len(curve) else [],
            "equity": clean(curve["equity"].tolist()),
            "cash": clean(curve["cash"].tolist()),
            "positions_value": clean(curve["positions_value"].tolist()),
        },
        "daily": {
            "date": [d.isoformat() for d in daily.index],
            "equity": clean(daily.tolist()),
            "drawdown": clean(m.drawdown_series.tolist()),
            "benchmark": bench,
        },
    }


def trades_payload(result: BacktestResult) -> list[dict[str, Any]]:
    out = []
    for i, t in enumerate(result.trades):
        out.append(
            clean(
                {
                    "id": i + 1,
                    "instrument": t.instrument,
                    "side": t.side,
                    "quantity": t.quantity,
                    "entry_time": t.entry_time.astimezone(IST),
                    "entry_price": t.entry_price,
                    "exit_time": t.exit_time.astimezone(IST),
                    "exit_price": t.exit_price,
                    "charges": t.charges,
                    "gross_pnl": t.gross_pnl,
                    "net_pnl": t.net_pnl,
                    "return_pct": t.net_pnl / (t.entry_price * t.quantity) * 100,
                    "exit_reason": t.exit_reason,
                    "bars_held": t.bars_held,
                }
            )
        )
    return out


def events_payload(result: BacktestResult) -> list[dict[str, Any]]:
    return [
        {
            "ts": e.ts.astimezone(IST).isoformat(),
            "instrument": e.instrument,
            "kind": e.kind,
            "message": e.message,
        }
        for e in result.events
    ]
