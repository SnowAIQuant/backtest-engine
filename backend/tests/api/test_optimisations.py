"""Grid search and walk-forward through the API, with the jobs run inline."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_holdout_enqueue, get_optimise_enqueue
from app.core.config import get_settings
from app.main import app
from tests.api.conftest import create_strategy, signup
from tests.optimise.helpers import FAST, SLOW, inline_holdout, inline_optimise


class OptQueue:
    def __init__(self) -> None:
        self.run_now = True
        self.calls: list[tuple[int, list[int]]] = []

    def __call__(self, optimisation_id: int, trial_ids: list[int]) -> str:
        self.calls.append((optimisation_id, trial_ids))
        return inline_optimise(optimisation_id, trial_ids) if self.run_now else "queued"


@pytest.fixture
def opt_queue() -> Iterator[OptQueue]:
    q = OptQueue()
    app.dependency_overrides[get_optimise_enqueue] = lambda: q
    app.dependency_overrides[get_holdout_enqueue] = lambda: inline_holdout
    yield q
    app.dependency_overrides.pop(get_optimise_enqueue, None)
    app.dependency_overrides.pop(get_holdout_enqueue, None)


def grid_body(strategy_id: int, **extra: Any) -> dict[str, Any]:
    return {
        "strategy_id": strategy_id,
        "ranges": [
            {"label": "fast EMA", "paths": FAST, "start": 3, "stop": 7, "step": 2},
            {"label": "slow EMA", "paths": SLOW, "start": 15, "stop": 25, "step": 5},
        ],
        "objective": "total_return",
        **extra,
    }


def test_grid_search(client: TestClient, auth: dict[str, str], opt_queue: OptQueue) -> None:
    strategy = create_strategy(client, auth)
    r = client.post("/optimisations", json=grid_body(strategy["id"]), headers=auth)
    assert r.status_code == 202, r.text
    opt = r.json()
    assert opt["kind"] == "grid" and opt["status"] == "succeeded", opt["error"]
    assert (opt["trials_done"], opt["trials_total"], opt["progress"]) == (9, 9, 1.0)
    assert len(opt_queue.calls[0][1]) == 9  # one task per combination, queued together

    trials = client.get(f"/optimisations/{opt['id']}/trials", headers=auth).json()
    assert len(trials) == 9 and all(t["status"] == "succeeded" for t in trials)
    assert {tuple(t["values"]) for t in trials} == {(f, s) for f in (3, 5, 7) for s in (15, 20, 25)}
    best = opt["result"]["best"]
    top = max(trials, key=lambda t: (t["metrics"]["objective"], t["metrics"]["trades"]))
    assert best["values"] == top["values"]
    assert best["metrics"]["objective"] == pytest.approx(top["metrics"]["total_return"])
    # ~13 months of synthetic data: too few trades to trust, and the UI is told so
    assert any(w["code"] == "low_trades" for w in opt["result"]["warnings"])
    assert opt["holdout"]["status"] == "none"
    assert client.post(f"/optimisations/{opt['id']}/holdout", headers=auth).status_code == 409

    listed = client.get(f"/optimisations?strategy_id={strategy['id']}", headers=auth).json()
    assert [o["id"] for o in listed] == [opt["id"]]


def test_walk_forward_with_holdout(
    client: TestClient, auth: dict[str, str], opt_queue: OptQueue
) -> None:
    strategy = create_strategy(client, auth)
    body = grid_body(
        strategy["id"],
        holdout_percent=20,
        walk_forward={"windows": 3, "in_sample_percent": 75, "anchored": True},
    )
    opt = client.post("/optimisations", json=body, headers=auth).json()
    assert opt["kind"] == "walk_forward" and opt["status"] == "succeeded", opt["error"]
    assert opt["trials_total"] == 27
    result = opt["result"]
    assert [w["index"] for w in result["windows"]] == [0, 1, 2]
    for w in result["windows"]:
        assert w["values"] is not None
        assert w["out_of_sample_metrics"]["trades"] >= 0
        assert w["in_sample"]["start"] == opt["periods"]["optimise"]["start"]  # anchored
    curve = result["out_of_sample_equity"]
    assert curve[0][1] == 100000 and len(curve) > 100
    assert curve[0][0] < opt["periods"]["windows"][0]["out_of_sample"]["start"] <= curve[1][0]
    assert curve[-1][0] <= opt["periods"]["windows"][-1]["out_of_sample"]["end"]
    assert set(result["out_of_sample"]) >= {"total_return", "cagr", "sharpe", "max_drawdown"}
    assert result["best"]["values"] == result["windows"][-1]["values"]

    # the holdout stays hidden until asked for, then shows the recommended parameters
    assert opt["holdout"]["status"] == "hidden" and opt["holdout"]["result"] is None
    shown = client.post(f"/optimisations/{opt['id']}/holdout", headers=auth).json()["holdout"]
    assert shown["status"] == "revealed" and shown["revealed_at"]
    assert shown["result"]["values"] == result["best"]["values"]
    assert shown["result"]["equity"][-1][0] <= shown["end"]
    assert shown["earlier_reveals"] == 0

    # a second optimisation of the same strategy knows the holdout was already seen
    second = client.post("/optimisations", json=body, headers=auth).json()
    after = client.post(f"/optimisations/{second['id']}/holdout", headers=auth).json()
    assert after["holdout"]["earlier_reveals"] == 1


def test_bad_requests(client: TestClient, auth: dict[str, str], opt_queue: OptQueue) -> None:
    sid = create_strategy(client, auth)["id"]

    def post(**extra: Any) -> Any:
        return client.post("/optimisations", json=grid_body(sid, **extra), headers=auth)

    r = post(ranges=[{"paths": [["entry", "long", "op"]], "start": 1, "stop": 2, "step": 1}])
    assert r.status_code == 422 and "is not a number" in r.json()["detail"]
    r = post(walk_forward={"windows": 12, "in_sample_percent": 90})
    assert r.status_code == 422 and "fewer windows" in r.json()["detail"]
    # decimal periods and period 0 are rejected by the spec: skipped, the rest are kept
    r = post(ranges=[{"paths": FAST, "start": 3, "stop": 4, "step": 0.5}])
    assert r.status_code == 202 and r.json()["trials_total"] == 2
    assert "integer" in r.json()["skipped"][0]
    r = post(ranges=[{"paths": FAST, "start": 0, "stop": 4, "step": 2}])
    assert r.status_code == 202
    assert r.json()["trials_total"] == 2 and "period" in r.json()["skipped"][0]


def test_limits(
    client: TestClient,
    auth: dict[str, str],
    opt_queue: OptQueue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = create_strategy(client, auth)["id"]
    monkeypatch.setattr(get_settings(), "max_optimisation_trials", 8)
    r = client.post("/optimisations", json=grid_body(sid), headers=auth)
    assert r.status_code == 422 and "limit is 8" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "max_optimisation_trials", 400)
    opt_queue.run_now = False  # stays queued
    first = client.post("/optimisations", json=grid_body(sid), headers=auth)
    assert first.status_code == 202 and first.json()["status"] == "queued"
    assert client.post("/optimisations", json=grid_body(sid), headers=auth).status_code == 429


def test_owner_only(client: TestClient, auth: dict[str, str], opt_queue: OptQueue) -> None:
    opt = client.post(
        "/optimisations", json=grid_body(create_strategy(client, auth)["id"]), headers=auth
    ).json()
    other = signup(client, "b@example.com")
    assert client.get(f"/optimisations/{opt['id']}", headers=other).status_code == 404
    assert client.get(f"/optimisations/{opt['id']}/trials", headers=other).status_code == 404
    assert client.delete(f"/optimisations/{opt['id']}", headers=other).status_code == 404
    assert client.delete(f"/optimisations/{opt['id']}", headers=auth).status_code == 204
    assert client.get(f"/optimisations/{opt['id']}", headers=auth).status_code == 404
