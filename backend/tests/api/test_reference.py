from __future__ import annotations

from fastapi.testclient import TestClient

from app.spec import INDICATORS


def test_spec_schema(client: TestClient) -> None:
    schema = client.get("/spec/schema").json()
    assert schema["title"] == "StrategySpec"
    assert "RSI" in schema["x-indicator-registry"]


def test_indicators(client: TestClient) -> None:
    items = {i["name"]: i for i in client.get("/indicators").json()}
    assert set(items) == set(INDICATORS)
    assert items["RSI"]["params"]["period"] == {"type": "int", "default": 14, "min": 1, "max": 500}
    assert items["MACD"]["outputs"] == ["macd", "signal", "histogram"]
    assert items["VWAP"]["intraday_only"] is True


def test_charges_profiles(client: TestClient) -> None:
    items = {p["name"]: p for p in client.get("/charges-profiles").json()}
    assert {"none", "zerodha_equity_delivery", "zerodha_equity_intraday"} <= set(items)
    assert items["zerodha_equity_delivery"]["segment"] == "equity_delivery"
