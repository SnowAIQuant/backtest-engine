from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.data.types import InstrumentInfo
from app.engine.run import main
from app.spec import StrategySpec
from tests.indicators.conftest import synthetic_bars

EXAMPLE = Path(__file__).resolve().parents[3] / "docs" / "examples" / "ema_crossover.json"


def fake_loader(
    spec: StrategySpec, warmup: int
) -> tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]:
    data, infos = {}, {}
    for i, inst in enumerate(spec.universe.instruments):
        key = f"{inst.exchange}:{inst.symbol}"
        data[key] = synthetic_bars(3000, seed=i, intraday=False)
        infos[key] = InstrumentInfo(inst.exchange, inst.symbol, "EQ")
    return data, infos


def fake_benchmark(spec: StrategySpec, key: str) -> pd.DataFrame:
    return synthetic_bars(3000, seed=99, intraday=False)


def missing_benchmark(spec: StrategySpec, key: str) -> pd.DataFrame:
    raise LookupError(f"unknown instrument {key}; ingest it first")


def test_cli_prints_summary(capsys: pytest.CaptureFixture[str]) -> None:
    argv = [str(EXAMPLE), "--trades", "--events", "3", "--monthly"]
    assert main(argv, loader=fake_loader, benchmark_loader=fake_benchmark) == 0
    out = capsys.readouterr().out
    for label in (
        "CAGR",
        "Sharpe",
        "Sortino",
        "Calmar",
        "Profit factor",
        "Time in market",
        "Benchmark       NSE:NIFTY50",
        "Alpha / beta",
        "Jan",
        "Year",
    ):
        assert label in out
    for label in (
        "Strategy        EMA 20/50 crossover",
        "Final equity",
        "Trades",
        "Charges",
        "next bar open",
    ):
        assert label in out


def test_cli_reports_invalid_spec(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"spec_version": "1.0"}')
    assert main([str(bad)], loader=fake_loader, benchmark_loader=fake_benchmark) == 2
    assert "invalid spec" in capsys.readouterr().err


def test_cli_runs_without_a_benchmark(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(EXAMPLE)], loader=fake_loader, benchmark_loader=missing_benchmark) == 0
    out = capsys.readouterr().out
    assert "benchmark skipped: unknown instrument NSE:NIFTY50" in out
    assert main([str(EXAMPLE), "--benchmark", "none"], loader=fake_loader) == 0
    assert "Benchmark" not in capsys.readouterr().out
