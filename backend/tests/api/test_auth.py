from __future__ import annotations

import datetime as dt

import jwt
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from tests.api.conftest import signup


def test_password_hashing() -> None:
    hashed = hash_password("correct-horse")
    assert hashed != "correct-horse"
    assert verify_password("correct-horse", hashed)
    assert not verify_password("wrong-horse", hashed)
    assert not verify_password("x", "not-a-hash")


def test_signup_login_me(client: TestClient) -> None:
    headers = signup(client, "Trader@Example.com")
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "trader@example.com"  # stored lower-case
    login = client.post(
        "/auth/login", json={"email": "trader@example.com", "password": "correct-horse"}
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"


def test_signup_rejects_duplicates_and_weak_input(client: TestClient) -> None:
    signup(client, "dup@example.com")
    again = client.post(
        "/auth/signup", json={"email": "DUP@example.com", "password": "correct-horse"}
    )
    assert again.status_code == 409
    assert (
        client.post(
            "/auth/signup", json={"email": "x@example.com", "password": "short"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/signup", json={"email": "not-an-email", "password": "long-enough"}
        ).status_code
        == 422
    )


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
