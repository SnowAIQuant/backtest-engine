"""Run a strategy spec against stored market data and print a summary.

python -m app.engine.run docs/examples/ema_crossover.json
python -m app.engine.run spec.json --fill-mode signal_close --trades --events 20
python -m app.engine.run spec.json --monthly --benchmark none --risk-free 0.07
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from app.data.calendar import IST
from app.data.types import InstrumentInfo
from app.engine.backtest import run_backtest
from app.engine.compiler import CompileError, compile_strategy
from app.engine.inputs import load_benchmark, load_inputs
from app.engine.models import FILL_MODE_LABELS, BacktestResult
from app.metrics import Metrics, compute_metrics
from app.metrics.text import format_metrics, format_returns_table
from app.spec import StrategySpec, format_errors, parse_strategy

BenchmarkLoader = Callable[[StrategySpec, str], pd.DataFrame]
Loader = Callable[[StrategySpec, int], tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]]


def load_from_db(
    spec: StrategySpec, warmup_bars: int
) -> tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]:
    """Adjusted bars from the database, starting early enough to warm indicators up."""
    from app.core.db import SessionLocal

    with SessionLocal() as session:
        return load_inputs(session, spec, warmup_bars)


def format_summary(result: BacktestResult, metrics: Metrics) -> str:
    lines = [
        f"Strategy        {result.strategy}",
        f"Fills           {FILL_MODE_LABELS[result.fill_mode]}",
        f"Warm-up bars    {result.warmup_bars}",
        format_metrics(metrics),
    ]
    reasons = pd.Series([t.exit_reason for t in result.trades]).value_counts()
    if len(reasons):
        lines.append("Exit reasons    " + ", ".join(f"{k} {v}" for k, v in reasons.items()))
    lines += [f"WARNING         {w}" for w in result.warnings]
    return "\n".join(lines)


def load_benchmark_from_db(spec: StrategySpec, key: str) -> pd.DataFrame:
    from app.core.db import SessionLocal

    with SessionLocal() as session:
        return load_benchmark(session, spec, key)


def main(
    argv: list[str] | None = None,
    loader: Loader = load_from_db,
    benchmark_loader: BenchmarkLoader = load_benchmark_from_db,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.engine.run",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("spec", type=Path, help="strategy spec JSON file")
    parser.add_argument("--fill-mode", choices=["next_open", "signal_close"], default="next_open")
    parser.add_argument("--trades", action="store_true", help="print every trade")
    parser.add_argument(
        "--events", type=int, default=0, metavar="N", help="print the last N events"
    )
    parser.add_argument(
        "--benchmark",
        default="NSE:NIFTY50",
        metavar="EXCHANGE:SYMBOL",
        help="buy-and-hold benchmark (default NSE:NIFTY50); 'none' to skip",
    )
    parser.add_argument(
        "--risk-free",
        type=float,
        default=None,
        metavar="RATE",
        help="annual risk-free rate as a fraction (default from settings: RISK_FREE_RATE)",
    )
    parser.add_argument("--monthly", action="store_true", help="print monthly returns")
    args = parser.parse_args(argv)

    try:
        spec = parse_strategy(args.spec.read_text("utf-8"))
        warmup = compile_strategy(spec).warmup_bars
        data, infos = loader(spec, warmup)
        result = run_backtest(spec, data, infos, fill_mode=args.fill_mode)
    except ValidationError as exc:
        print("invalid spec:\n" + "\n".join(format_errors(exc)), file=sys.stderr)
        return 2
    except (CompileError, ValueError, LookupError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    bench_bars = None
    bench_note = None
    if args.benchmark.lower() != "none":
        try:
            bench_bars = benchmark_loader(spec, args.benchmark)
            if bench_bars.empty:
                bench_note, bench_bars = f"no {args.benchmark} bars in the period", None
        except LookupError as exc:
            bench_note = str(exc)
    try:
        metrics = compute_metrics(
            result, bench_bars, benchmark_name=args.benchmark, risk_free_rate=args.risk_free
        )
    except ValueError as exc:  # benchmark does not cover the period
        bench_note = str(exc)
        metrics = compute_metrics(result, None, risk_free_rate=args.risk_free)
    print(format_summary(result, metrics))
    if bench_note:
        print(f"WARNING         benchmark skipped: {bench_note}")
    if args.monthly:
        print()
        print(format_returns_table(metrics.monthly_returns))
    if args.trades and result.trades:
        print()
        trades = result.trades_frame()
        for column in ("entry_time", "exit_time"):
            trades[column] = pd.to_datetime(trades[column], utc=True).dt.tz_convert(IST)
            trades[column] = trades[column].dt.strftime("%Y-%m-%d %H:%M")
        print(trades.round(2).to_string(index=False))
    if args.events:
        print()
        print("\n".join(str(e) for e in result.events[-args.events :]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
