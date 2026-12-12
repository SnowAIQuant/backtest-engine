"""Connecting Kite from the app: fake Kite and Redis, real database."""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.kite import get_kite_client
from app.core.config import get_settings
from app.data import kite_session
from app.data.kite_session import redis_store
from app.main import app
from app.store.models import KiteAccount
from tests.api.conftest import FakeStore, signup


class FakeKiteSite:
    """Kite's login. Each API key's secret is "<key>-secret"; the request token is the Zerodha
    user who logged in."""

    def __init__(self) -> None:
        self.invalidated: list[str] = []

    def __call__(self, api_key: str) -> FakeLogin:
        return FakeLogin(self, api_key)


class FakeLogin:
    def __init__(self, site: FakeKiteSite, api_key: str) -> None:
        self.site, self.api_key = site, api_key

    def login_url(self) -> str:
        return f"https://kite.test/connect/login?api_key={self.api_key}&v=3"

    def generate_session(self, request_token: str, api_secret: str) -> dict[str, str]:
        if request_token == "bad" or api_secret != f"{self.api_key}-secret":
            raise RuntimeError("invalid token")
        return {"access_token": f"token-{request_token}", "user_id": request_token}

    def invalidate_access_token(self, token: str) -> None:
        self.site.invalidated.append(token)


@pytest.fixture
def site(client: TestClient) -> FakeKiteSite:
    s = FakeKiteSite()
    app.dependency_overrides[get_kite_client] = lambda: s
    return s


@pytest.fixture
def store(client: TestClient, site: FakeKiteSite) -> FakeStore:
    s = FakeStore()
    app.dependency_overrides[redis_store] = lambda: s
    return s


def save_keys(client: TestClient, auth: dict[str, str], key: str = "mykey1") -> Any:
    body = {"api_key": key, "api_secret": f"{key}-secret"}
    return client.put("/kite/keys", json=body, headers=auth)


def state_for(client: TestClient, auth: dict[str, str]) -> str:
    url = client.post("/kite/login-url", headers=auth).json()["url"]
    back = parse_qs(urlparse(url).query)["redirect_params"][0]  # what Kite appends on return
    return str(parse_qs(back)["state"][0])


def login(client: TestClient, auth: dict[str, str], zerodha: str = "AB1234") -> Any:
    body = {"request_token": zerodha, "state": state_for(client, auth)}
    return client.post("/kite/session", json=body, headers=auth)


def test_connect_and_disconnect(
    client: TestClient, auth: dict[str, str], store: FakeStore, factory: sessionmaker[Session]
) -> None:
    def status() -> Any:
        return client.get("/kite/status", headers=auth).json()

    assert status() == {
        "has_keys": False, "connected": False, "kite_user": None, "expires_at": None
    }  # fmt: skip
    assert client.post("/kite/login-url", headers=auth).status_code == 409
    saved = save_keys(client, auth)
    assert saved.status_code == 200 and saved.json()["has_keys"]
    assert "secret" not in saved.text  # never sent to the browser ...
    r = login(client, auth)
    assert r.status_code == 200, r.text
    assert r.json()["connected"] and r.json()["kite_user"] == "AB1234"
    assert "token-" not in r.text
    (key,) = store.data
    assert "token-" not in store.data[key]  # ... nor stored in the clear
    with factory() as s:
        assert "secret" not in s.scalars(select(KiteAccount.api_secret)).one()
    assert 0 < (store.ttl[key] or 0) <= 24 * 3600  # gone by 06:00 IST
    after = client.delete("/kite/session", headers=auth).json()
    assert not after["connected"] and after["has_keys"] and after["kite_user"] == "AB1234"
    assert store.data == {}


def test_a_kite_account_belongs_to_one_email(
    client: TestClient, auth: dict[str, str], store: FakeStore, site: FakeKiteSite
) -> None:
    save_keys(client, auth)
    assert login(client, auth).status_code == 200
    other = signup(client, "b@example.com")
    r = save_keys(client, other)  # the same keys
    assert r.status_code == 409 and "already linked to another email" in r.json()["detail"]
    save_keys(client, other, "another1")  # the same Zerodha account through other keys
    r = login(client, other)
    assert r.status_code == 409 and "already linked to another email" in r.json()["detail"]
    assert site.invalidated == ["token-AB1234"]
    assert not client.get("/kite/status", headers=other).json()["connected"]
    assert login(client, other, "CD5678").status_code == 200  # their own account is fine
    assert login(client, auth).status_code == 200  # the first user still can, every day

    client.delete("/kite/keys", headers=auth)  # removing it frees it
    assert not client.get("/kite/status", headers=auth).json()["has_keys"]
    assert save_keys(client, other).status_code == 200
    assert login(client, other).status_code == 200


def test_typing_in_a_key_does_not_claim_it(
    client: TestClient, auth: dict[str, str], store: FakeStore
) -> None:
    squatter = signup(client, "b@example.com")
    assert save_keys(client, squatter).status_code == 200
    assert save_keys(client, auth).status_code == 200
    assert login(client, auth).status_code == 200
    assert login(client, squatter).status_code == 409


def test_new_keys_end_the_old_login(
    client: TestClient, auth: dict[str, str], store: FakeStore, site: FakeKiteSite
) -> None:
    save_keys(client, auth)
    login(client, auth)
    r = save_keys(client, auth, "newkey2").json()
    assert (r["has_keys"], r["connected"], r["kite_user"]) == (True, False, None)
    assert site.invalidated == ["token-AB1234"]


def test_a_login_belongs_to_the_user_who_started_it(
    client: TestClient, auth: dict[str, str], store: FakeStore
) -> None:
    save_keys(client, auth)
    other = signup(client, "b@example.com")
    body = {"request_token": "AB1234", "state": state_for(client, auth)}
    assert client.post("/kite/session", json=body, headers=other).status_code == 400
    body["state"] = "x.y.z"
    assert client.post("/kite/session", json=body, headers=auth).status_code == 400


def test_the_state_in_the_url_is_not_a_login_token(
    client: TestClient, auth: dict[str, str], store: FakeStore
) -> None:
    save_keys(client, auth)
    stolen = {"Authorization": f"Bearer {state_for(client, auth)}"}
    assert client.get("/auth/me", headers=stolen).status_code == 401


def test_errors(client: TestClient, auth: dict[str, str], store: FakeStore) -> None:
    assert client.get("/kite/status").status_code == 401
    assert save_keys(client, auth, "no spaces").status_code == 422
    save_keys(client, auth)
    assert login(client, auth, "bad").status_code == 502
    wrong = {"api_key": "mykey1", "api_secret": "not-the-secret"}
    client.put("/kite/keys", json=wrong, headers=auth)
    assert login(client, auth).status_code == 502


def test_login_expires_and_dies_with_the_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    s, store = get_settings(), FakeStore()
    kite_session.save(store, s, 1, "k", "t", "AB", dt.datetime.now(dt.UTC))
    assert kite_session.load(store, s, 1) is not None
    monkeypatch.setattr(s, "jwt_secret", "rotated")
    assert kite_session.load(store, s, 1) is None
    yesterday = dt.datetime.now(dt.UTC) - dt.timedelta(days=2)
    kite_session.save(store, s, 1, "k", "t", "AB", yesterday)
    assert kite_session.load(store, s, 1) is None
