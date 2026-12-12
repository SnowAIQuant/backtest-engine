from __future__ import annotations

import datetime as dt
from collections.abc import Callable

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.reset_password import main as reset_password
from tests.api.conftest import signup


def test_password_hashing() -> None:
    hashed = hash_password("correct-horse")
    assert hashed != "correct-horse"
    assert verify_password("correct-horse", hashed)
    assert not verify_password("wrong-horse", hashed)
    assert not verify_password("x", "not-a-hash")


GOOD = {"email": "Trader@Example.com", "password": "correct-horse"}


def test_signup_login_me(client: TestClient) -> None:
    r = client.post("/auth/signup", json=GOOD)
    assert r.status_code == 201, r.text
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "trader@example.com"  # stored lower-case
    login = client.post("/auth/login", json={**GOOD, "email": "trader@example.com"})
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"


def test_signup_rejects_duplicates_and_weak_input(client: TestClient) -> None:
    assert client.post("/auth/signup", json={**GOOD, "password": "short"}).status_code == 422
    assert client.post("/auth/signup", json={**GOOD, "email": "nope"}).status_code == 422
    assert client.post("/auth/signup", json=GOOD).status_code == 201
    assert client.post("/auth/signup", json=GOOD).status_code == 409
    assert client.post("/auth/signup", json={**GOOD, "email": "b@x.com"}).status_code == 201


def test_reset_password(client: TestClient, capsys: pytest.CaptureFixture[str]) -> None:
    def typed(*answers: str) -> Callable[[str], str]:
        left = iter(answers)
        return lambda prompt: next(left)

    assert reset_password([], typed()) == 1  # no account yet
    client.post("/auth/signup", json=GOOD)
    assert reset_password([], typed("short")) == 1
    assert reset_password([], typed("new-password", "other-password")) == 1
    assert client.post("/auth/login", json=GOOD).status_code == 200  # unchanged so far
    assert reset_password([], typed("new-password", "new-password")) == 0
    assert "new-password" not in capsys.readouterr().out
    assert client.post("/auth/login", json=GOOD).status_code == 401
    assert client.post("/auth/login", json={**GOOD, "password": "new-password"}).status_code == 200

    signup(client, "b@example.com")  # now it needs to know which
    assert reset_password([], typed()) == 1
    assert reset_password(["--email", "B@example.com"], typed("pass-word-2", "pass-word-2")) == 0


def test_wrong_password_and_missing_or_bad_tokens(client: TestClient) -> None:
    signup(client, "b@example.com")
    bad = client.post("/auth/login", json={"email": "b@example.com", "password": "wrong-horse"})
    assert bad.status_code == 401
    assert (
        client.post(
            "/auth/login", json={"email": "nobody@example.com", "password": "whatever1"}
        ).status_code
        == 401
    )
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    s = get_settings()
    forged = jwt.encode(
        {"sub": "1", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)},
        "other-secret",
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    expired = create_access_token(
        1, now=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=s.jwt_expire_minutes + 1)
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_endpoints_need_a_token(client: TestClient) -> None:
    for method, path in [
        ("get", "/strategies"),
        ("post", "/strategies"),
        ("get", "/backtests"),
        ("post", "/backtests"),
    ]:
        assert getattr(client, method)(path).status_code == 401, path
