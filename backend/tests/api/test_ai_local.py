"""The local (OpenAI-compatible) provider, through the same API and repair loop as Claude."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.local import answer_schema, from_openai, local_create, to_openai
from app.ai.prompt import CANNOT, SUBMIT, tools
from app.ai.service import NotConfiguredError
from app.api.ai import get_ai_create
from app.core.config import get_settings
from app.main import app
from tests.api.conftest import ema_spec

Reply = Callable[[dict[str, Any]], httpx.Response]


def completion(answer: Any, finish: str = "stop") -> httpx.Response:
    content = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
        },
    )


class FakeServer:
    def __init__(self, *replies: httpx.Response) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        self.requests.append(json.loads(request.content))
        return self.replies.pop(0)


def use(server: FakeServer) -> None:
    http = httpx.Client(base_url="http://local.test/v1/", transport=httpx.MockTransport(server))
    app.dependency_overrides[get_ai_create] = lambda: local_create(get_settings(), http)


@pytest.fixture(autouse=True)
def _cleanup() -> Any:
    yield
    app.dependency_overrides.pop(get_ai_create, None)


def submit(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "tool": SUBMIT,
        "input": {
            "spec": spec,
            "explanation": "A 5/20 EMA crossover.",
            "assumptions": [{"location": "exit.stop_loss", "text": "No stop given."}],
            "unsupported": [],
        },
    }


def test_answer_schema_keeps_references_resolvable() -> None:
    schema = answer_schema(tools())
    assert {o["properties"]["tool"]["const"] for o in schema["anyOf"]} == {SUBMIT, CANNOT}
    assert "StrategySpec" in schema["$defs"]
    assert all("$defs" not in o["properties"]["input"] for o in schema["anyOf"])
    refs = {
        m.split("/")[-1]
        for m in json.dumps(schema).split('"$ref": "')[1:]
        for m in [m.split('"')[0]]
    }
    assert refs <= set(schema["$defs"])


def test_repair_turn_and_success(client: TestClient, auth: dict[str, str]) -> None:
    bad = copy.deepcopy(ema_spec())
    bad["entry"]["long"]["left"]["params"]["period"] = 0
    server = FakeServer(completion(submit(bad)), completion(submit(ema_spec())))
    use(server)
    r = client.post("/ai/strategy-from-text", json={"text": "EMA cross"}, headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and body["attempts"] == 2
    assert body["spec"]["metadata"]["created_by"] == "ai"
    first, second = server.requests
    assert first["response_format"]["type"] == "json_schema"
    assert first["messages"][0]["role"] == "system" and SUBMIT in first["messages"][0]["content"]
    # the rejection reaches the model as text, after its own answer
    assert second["messages"][-2]["role"] == "assistant"
    assert "Error: The spec was rejected" in second["messages"][-1]["content"]
    assert "period" in second["messages"][-1]["content"]


def test_cannot_build_and_unparseable(client: TestClient, auth: dict[str, str]) -> None:
    server = FakeServer(
        completion("not json at all"),
        completion({"tool": CANNOT, "input": {"reason": "Needs options.", "unsupported": ["x"]}}),
    )
    use(server)
    r = client.post("/ai/strategy-from-text", json={"text": "sell straddles"}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "unsupported"
    assert "Answer by calling" in server.requests[1]["messages"][-1]["content"]


def test_cut_off_answer() -> None:
    assert (
        from_openai(
            {"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]}, 1
        ).stop_reason
        == "max_tokens"
    )


def test_server_down_is_a_readable_503() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    create = local_create(
        get_settings(),
        httpx.Client(base_url="http://local.test/v1/", transport=httpx.MockTransport(refuse)),
    )
    kwargs = {"system": "s", "tools": tools(), "messages": [{"role": "user", "content": "x"}]}
    with pytest.raises(NotConfiguredError, match="ollama serve"):
        create(**kwargs)
    assert to_openai(kwargs, "m")["model"] == "m"
