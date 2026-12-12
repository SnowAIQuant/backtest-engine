from __future__ import annotations

import copy

from fastapi.testclient import TestClient

from tests.api.conftest import create_strategy, ema_spec, signup


def test_create_get_list(client: TestClient, auth: dict[str, str]) -> None:
    created = create_strategy(client, auth)
    assert (created["name"], created["latest_version"], created["description"]) == (
        "EMA cross",
        1,
        "test strategy",
    )
    got = client.get(f"/strategies/{created['id']}", headers=auth).json()
    assert got["spec"]["entry"] == ema_spec()["entry"]
    listed = client.get("/strategies", headers=auth).json()
    assert [s["id"] for s in listed] == [created["id"]]


def test_saving_creates_versions(client: TestClient, auth: dict[str, str]) -> None:
    sid = create_strategy(client, auth)["id"]
    spec = ema_spec()
    spec["metadata"]["name"] = "EMA cross v2"
    spec["exit"]["stop_loss"]["percent"] = 5
    saved = client.put(f"/strategies/{sid}", json={"spec": spec}, headers=auth).json()
    assert (saved["latest_version"], saved["name"]) == (2, "EMA cross v2")
    assert saved["spec"]["metadata"]["version"] == 2  # the server numbers versions
    # Saving the same spec again adds nothing.
    again = client.put(f"/strategies/{sid}", json={"spec": spec}, headers=auth).json()
    assert again["latest_version"] == 2
    versions = client.get(f"/strategies/{sid}/versions", headers=auth).json()
    assert [v["version"] for v in versions] == [2, 1]
    v1 = client.get(f"/strategies/{sid}/versions/1", headers=auth).json()
    assert v1["spec"]["exit"]["stop_loss"]["percent"] == 3  # old versions never change
    assert client.get(f"/strategies/{sid}/versions/9", headers=auth).status_code == 404


def test_invalid_spec_is_rejected_with_paths(client: TestClient, auth: dict[str, str]) -> None:
    spec = ema_spec()
    spec["entry"]["long"]["left"]["ind"] = "RSX"
    r = client.post("/strategies", json={"spec": spec}, headers=auth)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["valid"] is False
    (err,) = detail["errors"]
    assert err["path"] == ["entry", "long", "left"]
    assert err["location"] == "entry.long.left"
    assert "unknown ind 'RSX'" in err["message"]


def test_validate_endpoint(client: TestClient, auth: dict[str, str]) -> None:
    ok = client.post("/strategies/validate", json={"spec": ema_spec()}, headers=auth).json()
    assert ok == {"valid": True, "errors": [], "warnings": []}

    bad = copy.deepcopy(ema_spec())
    bad["universe"]["instruments"].append({"type": "equity", "exchange": "NSE", "symbol": "NOPE"})
    bad["backtest"]["charges_profile"] = "acme"
    bad["entry"]["long"] = {
        "type": "all",
        "conditions": [
            {
                "type": "compare",
                "left": {"type": "price", "field": "volume"},
                "op": "gt",
                "right": {"type": "price", "field": "close"},
            }
        ],
    }
    out = client.post("/strategies/validate", json={"spec": bad}, headers=auth).json()
    assert not out["valid"]
    by_location = {e["location"]: e["message"] for e in out["errors"]}
    assert "cannot compare" in by_location["entry.long.conditions[0]"]
    assert "unknown charges profile 'acme'" in by_location["backtest.charges_profile"]
    assert "NSE:NOPE isn't in Kite's list" in by_location["universe.instruments[1]"]
    assert by_location == {e["location"]: e["message"] for e in out["errors"]}

    profile = copy.deepcopy(ema_spec())
    profile["backtest"]["charges_profile"] = "zerodha_equity_intraday"
    warn = client.post("/strategies/validate", json={"spec": profile}, headers=auth).json()
    assert warn["valid"] and warn["warnings"][0]["path"] == ["backtest", "charges_profile"]

    whole = client.post("/strategies/validate", json={"spec": {}}, headers=auth).json()
    assert {e["location"] for e in whole["errors"]} >= {"spec_version", "metadata", "entry"}


def test_users_only_see_their_own(client: TestClient, auth: dict[str, str]) -> None:
    sid = create_strategy(client, auth)["id"]
    other = signup(client, "other@example.com")
    assert client.get("/strategies", headers=other).json() == []
    for method, path in [
        ("get", f"/strategies/{sid}"),
        ("delete", f"/strategies/{sid}"),
        ("get", f"/strategies/{sid}/versions"),
    ]:
        assert getattr(client, method)(path, headers=other).status_code == 404
    assert (
        client.put(f"/strategies/{sid}", json={"spec": ema_spec()}, headers=other).status_code
        == 404
    )


def test_delete_removes_versions_and_runs(client: TestClient, auth: dict[str, str]) -> None:
    sid = create_strategy(client, auth)["id"]
    run = client.post("/backtests", json={"strategy_id": sid}, headers=auth).json()
    assert client.delete(f"/strategies/{sid}", headers=auth).status_code == 204
    assert client.get(f"/strategies/{sid}", headers=auth).status_code == 404
    assert client.get(f"/backtests/{run['id']}", headers=auth).status_code == 404
