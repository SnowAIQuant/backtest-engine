from __future__ import annotations

import datetime as dt
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.store.models import BacktestRun
from app.workers.jobs import execute_run, expire_stale_runs
from tests.api.conftest import Queue, create_strategy, ema_spec, signup


def start(
    client: TestClient, auth: dict[str, str], spec: dict[str, Any] | None = None, **body: Any
) -> dict[str, Any]:
    sid = create_strategy(client, auth, spec)["id"]
    r = client.post("/backtests", json={"strategy_id": sid, **body}, headers=auth)
    assert r.status_code == 202, r.text
    out: dict[str, Any] = r.json()
    return out


def test_queue_then_run_then_results(
    client: TestClient, auth: dict[str, str], queue: Queue
) -> None:
    run = start(client, auth)
    assert (run["status"], run["progress"], run["version"], run["timeframe"]) == (
        "queued",
        0,
        1,
        "1d",
    )
    assert run["instruments"] == ["NSE:TEST"]
    assert queue.ids == [run["id"]]
    assert client.get(f"/backtests/{run['id']}/results", headers=auth).status_code == 409

    assert execute_run(run["id"]) == "succeeded"

    status = client.get(f"/backtests/{run['id']}", headers=auth).json()
    assert (status["status"], status["progress"], status["stage"]) == ("succeeded", 1.0, "done")
    assert status["duration_seconds"] >= 0 and status["summary"]["trades"] > 0

    res = client.get(f"/backtests/{run['id']}/results", headers=auth).json()
    m = res["metrics"]
    assert m["start"] == "2020-03-01" and m["end"] == "2021-03-31"
    assert m["trades"]["count"] == len(res["trades"]) > 0
    assert m["benchmark"]["name"] == "NSE:NIFTY50"
    assert m["fill_mode_label"].startswith("next bar open")
    daily = res["equity"]["daily"]
    assert (
        len(daily["date"])
        == len(daily["equity"])
        == len(daily["drawdown"])
        == len(daily["benchmark"])
    )
    assert daily["equity"][0] == daily["benchmark"][0] == 100000
    assert res["equity"]["bars"]["equity"][-1] == pytest.approx(m["final_equity"])
    assert m["monthly_returns"]["years"] == [2020, 2021]
    trade = res["trades"][0]
    assert trade["entry_time"].endswith("+05:30")  # IST
    assert trade["net_pnl"] == pytest.approx(trade["gross_pnl"] - trade["charges"])

    events = client.get(
        f"/backtests/{run['id']}/events", params={"kind": "fill", "limit": 2}, headers=auth
    ).json()
    assert events["total"] == len(res["trades"]) and len(events["events"]) == 2

    prices = client.get(
        f"/backtests/{run['id']}/prices", params={"instrument": "NSE:TEST"}, headers=auth
    ).json()
    assert prices["timeframe"] == "1d" and len(prices["ts"]) == len(prices["close"]) > 300
    first_day = dt.datetime.fromtimestamp(prices["ts"][0], dt.UTC).date()
    assert first_day == dt.date(2020, 3, 1)  # 09:15 IST = 03:45 UTC, same date
    assert (
        client.get(
            f"/backtests/{run['id']}/prices", params={"instrument": "NSE:OTHER"}, headers=auth
        ).status_code
        == 404
    )

    listed = client.get("/backtests", headers=auth).json()
    assert [r["id"] for r in listed] == [run["id"]] and listed[0]["summary"] is not None


def test_end_to_end_through_the_api(client: TestClient, auth: dict[str, str], queue: Queue) -> None:
    queue.run_now = True  # the "worker" runs inside the request
    run = start(client, auth, fill_mode="signal_close", benchmark=None)
    assert run["status"] == "succeeded"
    res = client.get(f"/backtests/{run['id']}/results", headers=auth).json()
    assert res["metrics"]["benchmark"] is None
    assert res["equity"]["daily"]["benchmark"] is None
    assert "SIGNAL-BAR CLOSE" in res["metrics"]["fill_mode_label"]


def test_failures_are_reported(client: TestClient, auth: dict[str, str], queue: Queue) -> None:
    queue.run_now = True
    run = start(client, auth, benchmark="NSE:NOPE")  # a missing benchmark only warns
    res = client.get(f"/backtests/{run['id']}/results", headers=auth).json()
    assert any("benchmark skipped" in w for w in res["metrics"]["warnings"])

    no_data = ema_spec(start_date="2023-01-02", end_date="2023-06-30")  # after the data ends
    run = start(client, auth, no_data)
    assert (run["status"], run["error"]) == ("failed", "no bars in the requested period")


def test_job_timeout(
    client: TestClient, auth: dict[str, str], queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "job_timeout_seconds", 0)
    queue.run_now = True
    run = start(client, auth)
    assert run["status"] == "failed" and run["error"] == "timed out after 0 s"


def test_worker_bar_limit(
    client: TestClient, auth: dict[str, str], queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = start(client, auth)
    monkeypatch.setattr(get_settings(), "max_bars_per_run", 100)  # tightened after queueing
    assert execute_run(run["id"]) == "failed"
    error = client.get(f"/backtests/{run['id']}", headers=auth).json()["error"]
    assert "exceeds the limit of 100" in error


def test_request_limits(
    client: TestClient, auth: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = create_strategy(client, auth, ema_spec(start_date="2000-01-03", end_date="2024-12-31"))[
        "id"
    ]
    r = client.post("/backtests", json={"strategy_id": sid}, headers=auth)
    assert r.status_code == 422 and "limited to" in r.json()["detail"]

    monkeypatch.setattr(get_settings(), "max_bars_per_run", 50)
    sid = create_strategy(client, auth)["id"]
    r = client.post("/backtests", json={"strategy_id": sid}, headers=auth)
    assert r.status_code == 422 and "exceeds the limit of 50" in r.json()["detail"]


def test_concurrent_job_limit_and_stale_runs(
    client: TestClient, auth: dict[str, str], factory: sessionmaker[Session]
) -> None:
    limit = get_settings().max_concurrent_jobs_per_user
    sid = create_strategy(client, auth)["id"]
    ids = [
        client.post("/backtests", json={"strategy_id": sid}, headers=auth).json()["id"]
        for _ in range(limit)
    ]
    blocked = client.post("/backtests", json={"strategy_id": sid}, headers=auth)
    assert blocked.status_code == 429
    # Another user is not affected.
    other = signup(client, "other@example.com")
    other_sid = create_strategy(client, other)["id"]
    assert (
        client.post("/backtests", json={"strategy_id": other_sid}, headers=other).status_code == 202
    )
    # A run whose worker died is failed after the timeout, freeing a slot.
    with factory.begin() as s:
        run = s.get(BacktestRun, ids[0])
        assert run is not None
        run.status = "running"
        run.started_at = dt.datetime.now(dt.UTC) - dt.timedelta(
            seconds=get_settings().job_timeout_seconds + 120
        )
    assert client.post("/backtests", json={"strategy_id": sid}, headers=auth).status_code == 202
    lost = client.get(f"/backtests/{ids[0]}", headers=auth).json()
    assert lost["status"] == "failed" and "lost" in lost["error"]
    with factory() as s:
        assert expire_stale_runs(s) == 0


def test_enqueue_failure_marks_the_run_failed(client: TestClient, auth: dict[str, str]) -> None:
    from app.api.deps import get_enqueue
    from app.main import app

    def broken(run_id: int) -> str:
        raise ConnectionError("redis down")

    app.dependency_overrides[get_enqueue] = lambda: broken
    sid = create_strategy(client, auth)["id"]
    r = client.post("/backtests", json={"strategy_id": sid}, headers=auth)
    assert r.status_code == 503
    (run,) = client.get("/backtests", headers=auth).json()
    assert run["status"] == "failed" and "ConnectionError" in run["error"]


def test_runs_are_private_and_version_pinned(
    client: TestClient, auth: dict[str, str], queue: Queue
) -> None:
    sid = create_strategy(client, auth)["id"]
    spec = ema_spec()
    spec["exit"]["stop_loss"]["percent"] = 6
    client.put(f"/strategies/{sid}", json={"spec": spec}, headers=auth)
    run = client.post("/backtests", json={"strategy_id": sid, "version": 1}, headers=auth).json()
    assert run["version"] == 1
    assert (
        client.post("/backtests", json={"strategy_id": sid, "version": 7}, headers=auth).status_code
        == 404
    )
    other = signup(client, "other@example.com")
    assert client.get(f"/backtests/{run['id']}", headers=other).status_code == 404
    assert client.post("/backtests", json={"strategy_id": sid}, headers=other).status_code == 404
    assert client.get("/backtests", headers=other).json() == []
    assert len(client.get("/backtests", params={"strategy_id": sid}, headers=auth).json()) == 1


def test_real_celery_worker(client: TestClient, auth: dict[str, str]) -> None:
    """The real task through Redis and an in-process Celery worker."""
    import redis
    from celery.contrib.testing.worker import start_worker

    from app.api.deps import get_enqueue
    from app.main import app
    from app.workers.celery_app import celery_app
    from app.workers.tasks import enqueue_backtest

    try:
        redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=1).ping()
    except redis.exceptions.ConnectionError:
        pytest.skip("Redis not reachable")
    app.dependency_overrides[get_enqueue] = lambda: enqueue_backtest
    queue_name = f"test-{time.time_ns()}"  # don't hand the job to a docker worker
    celery_app.conf.task_default_queue = queue_name
    try:
        with start_worker(celery_app, pool="solo", perform_ping_check=False, queues=[queue_name]):
            run = start(client, auth)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                status = client.get(f"/backtests/{run['id']}", headers=auth).json()
                if status["status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.2)
    finally:
        celery_app.conf.task_default_queue = "celery"
    assert status["status"] == "succeeded", status
    assert status["params"] == {"fill_mode": "next_open", "benchmark": "NSE:NIFTY50"}
    assert client.get(f"/backtests/{run['id']}/results", headers=auth).status_code == 200
