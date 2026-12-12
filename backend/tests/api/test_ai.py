"""POST /ai/strategy-from-text with the Anthropic API mocked (real SDK response types)."""

from __future__ import annotations

import copy
import itertools
from collections.abc import Iterator
from typing import Any

import pytest
from anthropic.types.beta import BetaMessage
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.prompt import CANNOT, SUBMIT, system_prompt, tools
from app.ai.service import NotConfiguredError
from app.api.ai import get_ai_create
from app.core.config import get_settings
from app.main import app
from app.spec import INDICATORS
from app.store.models import AiRequest
from tests.api.conftest import Json, ema_spec

_ids = itertools.count(1)


def tool_message(name: str, data: Json, stop: str = "tool_use") -> BetaMessage:
    return BetaMessage.model_validate(
        {
            "id": f"msg_{next(_ids)}",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": [
                {"type": "text", "text": "Here you go."},
                {"type": "tool_use", "id": f"toolu_{next(_ids)}", "name": name, "input": data},
            ],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }
    )


def text_message(text: str, stop: str = "end_turn") -> BetaMessage:
    return BetaMessage.model_validate(
        {
            "id": f"msg_{next(_ids)}",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )


def submit(spec: Json, **extra: Any) -> BetaMessage:
    return tool_message(
        SUBMIT,
        {
            "spec": spec,
            "explanation": "Buys when the 5-day EMA crosses above the 20-day EMA.",
            "assumptions": [
                {"location": "backtest.start_date", "text": "Tested from March 2020."},
                {"location": "", "text": "Trades NSE:TEST, the only instrument with data."},
            ],
            "unsupported": [],
            **extra,
        },
    )


class FakeClaude:
    """Returns scripted responses and records each request."""

    def __init__(self, *responses: BetaMessage | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> BetaMessage:
        self.requests.append(copy.deepcopy(kwargs))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def claude() -> Iterator[list[FakeClaude]]:
    holder: list[FakeClaude] = [FakeClaude()]
    app.dependency_overrides[get_ai_create] = lambda: holder[0]
    yield holder
    app.dependency_overrides.pop(get_ai_create, None)


def ask(client: TestClient, auth: dict[str, str], text: str, current: Json | None = None) -> Any:
    body: Json = {"text": text}
    if current is not None:
        body["current_spec"] = current
    return client.post("/ai/strategy-from-text", json=body, headers=auth)


def rows(factory: sessionmaker[Session]) -> list[AiRequest]:
    with factory() as s:
        return list(s.scalars(select(AiRequest).order_by(AiRequest.id)))


def test_valid_output(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    factory: sessionmaker[Session],
) -> None:
    fake = claude[0] = FakeClaude(submit(ema_spec()))
    r = ask(client, auth, "Buy TEST when the 5 EMA crosses above the 20 EMA, 3% stop")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "ok"
    assert out["attempts"] == 1
    assert out["spec"]["metadata"] == {**ema_spec()["metadata"], "created_by": "ai"}
    assert out["spec"]["entry"] == ema_spec()["entry"]
    assert out["explanation"].startswith("Buys when")
    assert out["assumptions"][0] == {
        "path": ["backtest", "start_date"],
        "location": "backtest.start_date",
        "message": "Tested from March 2020.",
    }
    assert out["assumptions"][1]["path"] == []
    assert r.headers["X-AI-Remaining-Hour"] == str(get_settings().ai_requests_per_hour - 1)

    # what the model was sent
    (req,) = fake.requests
    assert req["model"] == get_settings().anthropic_model
    assert [t["name"] for t in req["tools"]] == [SUBMIT, CANNOT]
    assert req["tool_choice"] == {"type": "auto"}
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    first = req["messages"][0]["content"]
    assert "NSE:TEST (Test Industries): 1d 2020-01-01.." in first
    assert "<request>\nBuy TEST when" in first
    assert "Current strategy spec" not in first

    # logged for debugging, without the API key
    (row,) = rows(factory)
    assert (row.status, row.attempts, row.modifies_spec) == ("ok", 1, False)
    assert row.turns[0]["tool"] == SUBMIT
    assert row.input_tokens == 100 and row.output_tokens == 50
    assert row.result is not None and row.result["spec"] == out["spec"]


def test_invalid_then_repaired(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    factory: sessionmaker[Session],
) -> None:
    bad = ema_spec()
    bad["entry"]["long"]["left"]["params"] = {"period": 0}  # out of range
    bad["universe"]["instruments"][0]["symbol"] = "NOPE"  # no market data
    fake = claude[0] = FakeClaude(submit(bad), submit(ema_spec()))
    r = ask(client, auth, "EMA crossover on TEST")
    assert r.status_code == 200, r.text
    assert r.json()["attempts"] == 2

    # the second request carries the model's own turn and the errors as a tool result
    second = fake.requests[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    tool_use = second[1]["content"][1]
    (result,) = second[2]["content"]
    assert result["type"] == "tool_result" and result["is_error"] is True
    assert result["tool_use_id"] == tool_use.id
    assert "entry.long.left.params.period" in result["content"]
    assert f"call {SUBMIT} again" in result["content"]

    (row,) = rows(factory)
    assert row.status == "ok" and row.attempts == 2
    assert any("period" in e for e in row.turns[0]["errors"])


def test_unknown_instrument_is_repaired(
    client: TestClient, auth: dict[str, str], claude: list[FakeClaude]
) -> None:
    bad = ema_spec()
    bad["universe"]["instruments"][0]["symbol"] = "NOPE"
    fake = claude[0] = FakeClaude(submit(bad), submit(ema_spec()))
    assert ask(client, auth, "EMA crossover").status_code == 200
    (result,) = fake.requests[1]["messages"][2]["content"]
    assert "NSE:NOPE isn't in Kite's list" in result["content"]


def test_unsupported_request(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    factory: sessionmaker[Session],
) -> None:
    claude[0] = FakeClaude(
        tool_message(
            CANNOT,
            {
                "reason": "The platform can't read news or social media.",
                "unsupported": ["Buying when a CEO tweets about the company"],
            },
        )
    )
    r = ask(client, auth, "Buy Tesla whenever Elon tweets")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "unsupported"
    assert out["spec"] is None
    assert "news" in out["explanation"]
    assert out["unsupported"] == ["Buying when a CEO tweets about the company"]
    assert rows(factory)[0].status == "unsupported"


def test_partly_unsupported_keeps_the_spec(
    client: TestClient, auth: dict[str, str], claude: list[FakeClaude]
) -> None:
    claude[0] = FakeClaude(submit(ema_spec(), unsupported=["Only when FII flows are positive"]))
    out = ask(client, auth, "EMA cross, only when FIIs are buying").json()
    assert out["status"] == "ok"
    assert out["unsupported"] == ["Only when FII flows are positive"]


def test_gives_up_after_two_repairs(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    factory: sessionmaker[Session],
) -> None:
    bad = ema_spec()
    bad["sizing"] = {"type": "lots", "lots": 1}
    fake = claude[0] = FakeClaude(submit(bad), submit(bad), submit(bad))
    r = ask(client, auth, "EMA crossover")
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "after 3 attempts" in detail["message"]
    assert detail["errors"][0]["path"][0] == "sizing"
    assert len(fake.requests) == 3
    (row,) = rows(factory)
    assert (row.status, row.attempts) == ("invalid", 3)


def test_follow_up_modifies_the_current_spec(
    client: TestClient, auth: dict[str, str], claude: list[FakeClaude]
) -> None:
    current = ema_spec()
    current["metadata"]["version"] = 4
    changed = copy.deepcopy(current)
    changed["metadata"]["version"] = 1  # the model's guess is overridden
    changed["exit"]["stop_loss"] = {"type": "pct", "percent": 2}
    fake = claude[0] = FakeClaude(submit(changed))
    out = ask(client, auth, "make the stop-loss 2%", current).json()
    assert out["spec"]["exit"]["stop_loss"] == {"type": "pct", "percent": 2}
    assert out["spec"]["metadata"]["version"] == 4
    first = fake.requests[0]["messages"][0]["content"]
    assert "Current strategy spec" in first and '"percent": 3' in first


def test_prose_answer_gets_a_nudge(
    client: TestClient, auth: dict[str, str], claude: list[FakeClaude]
) -> None:
    fake = claude[0] = FakeClaude(text_message("Sure! What timeframe?"), submit(ema_spec()))
    assert ask(client, auth, "EMA crossover").status_code == 200
    assert fake.requests[1]["messages"][-1] == {
        "role": "user",
        "content": f"Answer by calling {SUBMIT} or {CANNOT}.",
    }


def test_refusal_and_service_errors(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    factory: sessionmaker[Session],
) -> None:
    claude[0] = FakeClaude(text_message("", stop="refusal"))
    r = ask(client, auth, "something")
    assert r.status_code == 422 and "declined" in r.json()["detail"]["message"]

    claude[0] = FakeClaude(NotConfiguredError("set ANTHROPIC_API_KEY"))
    r = ask(client, auth, "something")
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]["message"]
    assert [row.status for row in rows(factory)] == ["refused", "error"]


def test_rate_limit(
    client: TestClient,
    auth: dict[str, str],
    claude: list[FakeClaude],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "ai_requests_per_hour", 2)
    claude[0] = FakeClaude(*(submit(ema_spec()) for _ in range(2)))
    assert ask(client, auth, "one").status_code == 200
    assert ask(client, auth, "two").status_code == 200
    r = ask(client, auth, "three")
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 3000
    assert "2 AI requests for this hour" in r.json()["detail"]


def test_requires_sign_in_and_checks_input(client: TestClient, auth: dict[str, str]) -> None:
    assert client.post("/ai/strategy-from-text", json={"text": "hello"}).status_code == 401
    assert ask(client, auth, "x" * 5000).status_code == 422


def test_prompt_covers_the_registry() -> None:
    prompt = system_prompt()
    for name in INDICATORS:
        assert f"- {name}:" in prompt
    for op in ("crosses_above", "crosses_below", "gte"):
        assert f"- {op}:" in prompt
    assert "09:15-15:30 IST" in prompt and "open of bar t+1" in prompt
    schema = tools()[0]["input_schema"]
    assert schema["properties"]["spec"] == {"$ref": "#/$defs/StrategySpec"}
    assert "metadata" in schema["$defs"]["StrategySpec"]["properties"]
