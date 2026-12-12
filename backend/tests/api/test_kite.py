"""Connecting Kite from the app and downloading with it: fake Kite and Redis, real database."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.api.kite import get_kite_client, get_kite_enqueue
from app.core.config import get_settings
from app.data import kite_session
from app.data.kite_session import redis_store
from app.data.repository import load_bars
from app.main import app
from app.workers.kite_jobs import LOCK, run_download
from tests.api.conftest import signup
from tests.data.test_kite import FakeKite, source


class FakeStore:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}

    def get(self, name: str) -> Any:
        return self.data.get(name)

    def set(self, name: str, value: str, *, ex: int | None = None, nx: bool = False) -> Any:
        if nx and name in self.data:
            return None
        self.data[name], self.ttl[name] = value, ex
        return True

    def delete(self, *names: str) -> Any:
        for n in names:
            self.data.pop(n, None)


class FakeLogin:
    def __init__(self) -> None:
        self.invalidated: list[str] = []

    def login_url(self) -> str:
        return "https://kite.test/connect/login?api_key=k&v=3"

    def generate_session(self, request_token: str, api_secret: str) -> dict[str, str]:
        assert api_secret == "shh"
        if request_token != "good":
            raise RuntimeError("invalid token")
        return {"access_token": "secret-token", "user_id": "AB1234"}

    def invalidate_access_token(self, token: str) -> None:
        self.invalidated.append(token)


class TokenException(Exception):  # noqa: N818 (named like kiteconnect's)
    pass


@pytest.fixture
def store(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeStore]:
    s = FakeStore()
    monkeypatch.setattr(get_settings(), "kite_api_key", "k")
    monkeypatch.setattr(get_settings(), "kite_api_secret", SecretStr("shh"))
    login = FakeLogin()
    app.dependency_overrides[redis_store] = lambda: s
    app.dependency_overrides[get_kite_client] = lambda: lambda settings: login
    app.dependency_overrides[get_kite_enqueue] = lambda: lambda *a: "task"
    yield s


def state_for(client: TestClient, auth: dict[str, str]) -> str:
    url = client.post("/kite/login-url", headers=auth).json()["url"]
    back = parse_qs(urlparse(url).query)["redirect_params"][0]  # what Kite appends on return
    return str(parse_qs(back)["state"][0])


def connect(client: TestClient, auth: dict[str, str]) -> Any:
    body = {"request_token": "good", "state": state_for(client, auth)}
    return client.post("/kite/session", json=body, headers=auth)


def test_connect_and_disconnect(client: TestClient, auth: dict[str, str], store: FakeStore) -> None:
    before = client.get("/kite/status", headers=auth).json()
    assert before["configured"] and not before["connected"]
    r = connect(client, auth)
    assert r.status_code == 200, r.text
    assert r.json()["connected"] and r.json()["kite_user"] == "AB1234"
    assert "secret-token" not in r.text  # never sent to the browser ...
    (key,) = store.data
    assert "secret-token" not in store.data[key]  # ... nor stored in the clear
    assert 0 < (store.ttl[key] or 0) <= 24 * 3600  # gone by 06:00 IST
    assert client.delete("/kite/session", headers=auth).json()["connected"] is False
    assert store.data == {}


def test_a_login_belongs_to_the_user_who_started_it(
    client: TestClient, auth: dict[str, str], store: FakeStore
) -> None:
    state = state_for(client, auth)
    other = signup(client, "b@example.com")
    body = {"request_token": "good", "state": state}
    assert client.post("/kite/session", json=body, headers=other).status_code == 400
    forged = {"request_token": "good", "state": "x.y.z"}
    assert client.post("/kite/session", json=forged, headers=auth).status_code == 400
    connect(client, auth)
    assert not client.get("/kite/status", headers=other).json()["connected"]


def test_the_state_in_the_url_is_not_a_login_token(
    client: TestClient, auth: dict[str, str], store: FakeStore
) -> None:
    stolen = {"Authorization": f"Bearer {state_for(client, auth)}"}
    assert client.get("/auth/me", headers=stolen).status_code == 401


def test_errors(
    client: TestClient,
    auth: dict[str, str],
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = {"symbols": ["RELIANCE"], "start": "2024-01-01"}
    assert client.get("/kite/status").status_code == 401
    assert client.post("/kite/download", json=order, headers=auth).status_code == 409
    bad = {"request_token": "bad", "state": state_for(client, auth)}
    assert client.post("/kite/session", json=bad, headers=auth).status_code == 502
    connect(client, auth)
    assert client.post("/kite/download", json=order, headers=auth).status_code == 202
    assert client.post("/kite/download", json=order, headers=auth).status_code == 429
    monkeypatch.setattr(get_settings(), "kite_api_secret", None)
    assert client.get("/kite/status", headers=auth).json()["configured"] is False
    assert client.post("/kite/login-url", headers=auth).status_code == 503


def test_download(
    client: TestClient,
    auth: dict[str, str],
    store: FakeStore,
    factory: sessionmaker[Session],
) -> None:
    kite = FakeKite()
    app.dependency_overrides[get_kite_enqueue] = lambda: (
        lambda *a: run_download(
            *a, store=store, source_for=lambda s, token: source(kite), factory=factory
        )
    )
    connect(client, auth)
    body = {"symbols": ["reliance", " RELIANCE", "NOPE"], "start": "2024-06-03"}
    job = client.post("/kite/download", json=body, headers=auth).json()["download"]
    assert job["status"] == "succeeded" and job["total"] == 2
    good, bad = job["results"]
    assert good["symbol"] == "RELIANCE" and good["bars"] > 0 and good["error"] is None
    assert "NOPE is not an equity" in bad["error"]  # reported; the rest still ran
    assert LOCK not in store.data

    # a later start still refreshes from the first stored bar, so there's no seam
    kite.calls.clear()
    body = {"symbols": ["RELIANCE"], "start": "2024-12-02"}
    assert client.post("/kite/download", json=body, headers=auth).status_code == 202
    assert kite.calls[0][1].date() == dt.date(2024, 6, 3)
    with factory() as s:
        assert len(load_bars(s, "NSE", "RELIANCE", "1d")) == good["bars"]


def test_a_login_ended_by_kite_is_forgotten(
    client: TestClient, auth: dict[str, str], store: FakeStore, factory: sessionmaker[Session]
) -> None:
    class Ended(FakeKite):
        def historical_data(self, *a: Any) -> list[dict[str, Any]]:
            raise TokenException("Incorrect access_token")

    app.dependency_overrides[get_kite_enqueue] = lambda: (
        lambda *a: run_download(
            *a, store=store, source_for=lambda s, token: source(Ended()), factory=factory
        )
    )
    connect(client, auth)
    body = {"symbols": ["RELIANCE"], "start": "2024-06-03"}
    r = client.post("/kite/download", json=body, headers=auth).json()
    assert r["connected"] is False
    assert r["download"]["status"] == "failed" and "Connect again" in r["download"]["error"]


def test_login_expires_and_dies_with_the_keys(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    kite_session.save(store, s, 1, "t", "AB", dt.datetime.now(dt.UTC))
    assert kite_session.load(store, s, 1) is not None
    monkeypatch.setattr(s, "kite_api_secret", SecretStr("rotated"))
    assert kite_session.load(store, s, 1) is None
    kite_session.save(store, s, 1, "t", "AB", dt.datetime.now(dt.UTC) - dt.timedelta(days=2))
    assert kite_session.load(store, s, 1) is None
