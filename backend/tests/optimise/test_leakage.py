"""No out-of-sample data reaches optimisation.

1. ``evaluate`` hands the engine only bars up to the period's end, even if the loader returns
   more.
2. End to end (database, workers): every in-sample trial loads and backtests only bars up to
   its in-sample end; out-of-sample tests stop at their window's end; nothing touches the
   holdout until it is revealed.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app.optimise.evaluate as evaluate_module
import app.workers.optimise_jobs as jobs_module
from app.api.deps import get_holdout_enqueue, get_optimise_enqueue
from app.data.calendar import IST
from app.data.types import InstrumentInfo
from app.engine.backtest import run_backtest as real_run
from app.engine.inputs import load_inputs as real_load
from app.main import app
from app.optimise.evaluate import evaluate
from app.optimise.windows import Period
from app.spec import StrategySpec
from tests.api.conftest import create_strategy, ema_spec
from tests.indicators.conftest import synthetic_bars
from tests.optimise.helpers import FAST, SLOW, inline_holdout, inline_optimise


def last_day(frames: dict[str, pd.DataFrame]) -> dt.date:
    days: list[dt.date] = [
        pd.Timestamp(f["ts"].max()).tz_convert(IST).date() for f in frames.values()
    ]
    return max(days)


def test_evaluate_cuts_bars_after_the_period(monkeypatch: pytest.MonkeyPatch) -> None:
    bars = synthetic_bars(500, seed=3, intraday=False)  # 2020-01-01 .. 2021-05-14
    seen: list[dt.date] = []

    def spy(spec: StrategySpec, data: dict[str, pd.DataFrame], *a: Any, **kw: Any) -> Any:
        seen.append(last_day(data))
        return real_run(spec, data, *a, **kw)

    monkeypatch.setattr(evaluate_module, "run_backtest", spy)

    def leaky_loader(
        spec: StrategySpec, warmup: int
    ) -> tuple[dict[str, pd.DataFrame], dict[str, InstrumentInfo]]:
        return {"NSE:TEST": bars}, {}  # everything, future included

    period = Period(dt.date(2020, 3, 1), dt.date(2020, 9, 30))
    spec = ema_spec()
    spec["metadata"]["created_by"] = "test"
    metrics, equity = evaluate(spec, period, leaky_loader, objective="sharpe")
    assert seen == [dt.date(2020, 9, 30)]
    assert equity.index.max() <= dt.date(2020, 9, 30)
    assert metrics.trades >= 0


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, dt.date, dt.date, dt.date]]]:
    """Records (what, period end, last bar the database returned, last bar the engine got)."""
    calls: list[tuple[str, dt.date, dt.date, dt.date]] = []
    loaded: dict[str, dt.date] = {}

    def load(session: Any, spec: StrategySpec, warmup: int) -> Any:
        data, infos = real_load(session, spec, warmup)
        loaded["last"] = last_day(data)
        return data, infos

    def run(spec: StrategySpec, data: dict[str, pd.DataFrame], *a: Any, **kw: Any) -> Any:
        calls.append(("run", spec.backtest.end_date, loaded["last"], last_day(data)))
        return real_run(spec, data, *a, **kw)

    monkeypatch.setattr(jobs_module, "load_inputs", load)
    monkeypatch.setattr(evaluate_module, "run_backtest", run)
    yield calls


def test_walk_forward_never_sees_the_future(
    client: TestClient,
    auth: dict[str, str],
    spy: list[tuple[str, dt.date, dt.date, dt.date]],
) -> None:
    app.dependency_overrides[get_optimise_enqueue] = lambda: inline_optimise
    app.dependency_overrides[get_holdout_enqueue] = lambda: inline_holdout
    strategy = create_strategy(client, auth)
    body = {
        "strategy_id": strategy["id"],
        "ranges": [
            {"label": "fast", "paths": FAST, "start": 3, "stop": 7, "step": 2},
            {"label": "slow", "paths": SLOW, "start": 15, "stop": 25, "step": 10},
        ],
        "holdout_percent": 20,
        "walk_forward": {"windows": 3, "in_sample_percent": 75},
    }
    r = client.post("/optimisations", json=body, headers=auth)
    assert r.status_code == 202, r.text
    opt = r.json()
    assert opt["status"] == "succeeded", opt["error"]
    holdout_start = dt.date.fromisoformat(opt["periods"]["holdout"]["start"])
    windows = opt["periods"]["windows"]
    in_sample_ends = {dt.date.fromisoformat(w["in_sample"]["end"]) for w in windows}
    oos_ends = {dt.date.fromisoformat(w["out_of_sample"]["end"]) for w in windows}

    # 6 combos x 3 in-sample periods, then 3 out-of-sample tests
    assert len(spy) == 6 * 3 + 3
    for _, end, loaded, used in spy:
        assert loaded <= end and used <= end  # neither the database nor the engine went past
        assert end < holdout_start
        assert end in in_sample_ends | oos_ends
    trials = client.get(f"/optimisations/{opt['id']}/trials", headers=auth).json()
    for t in trials:
        w = windows[t["window"]]
        assert t["end_date"] == w["in_sample"]["end"]  # trials only ever cover in-sample days

    # the holdout is read only when revealed
    assert opt["holdout"]["status"] == "hidden" and opt["holdout"]["result"] is None
    spy.clear()
    r = client.post(f"/optimisations/{opt['id']}/holdout", headers=auth)
    assert r.json()["holdout"]["status"] == "revealed"
    ((_, end, loaded, used),) = spy
    assert end == dt.date.fromisoformat(opt["periods"]["holdout"]["end"])
    assert used >= holdout_start
    app.dependency_overrides.pop(get_optimise_enqueue)
    app.dependency_overrides.pop(get_holdout_enqueue)
