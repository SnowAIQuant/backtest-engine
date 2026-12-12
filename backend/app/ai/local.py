"""A local model behind an OpenAI-compatible server (Ollama, llama.cpp, vLLM, LM Studio).

``local_create`` accepts the same arguments as ``client.beta.messages.create`` (built by
``service._request``) and returns an object shaped like its response, so the repair loop,
validation and logging in ``service.py`` are shared by both providers.

Tool calling varies a lot between local models and servers, so instead the server is asked
for one JSON *answer* constrained to a schema (``response_format: json_schema``; the server
turns it into a grammar):

    {"tool": "submit_strategy" | "cannot_build", "input": {...that tool's input...}}

which becomes a ``tool_use`` block. Validation still happens server-side exactly as for
Claude: a local model can produce a worse spec, never an unchecked one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai.service import AiError, CreateMessage, NotConfiguredError
from app.core.config import Settings


class LocalBusyError(AiError):
    status = 503


@dataclass
class Block:
    type: str
    text: str = ""
    id: str = ""
    name: str = ""
    input: Any = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Response:
    content: list[Block]
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


def answer_schema(tools: list[dict[str, Any]]) -> dict[str, Any]:
    """One object: which tool, and that tool's input. ``$defs`` are hoisted to the root so
    the tools' ``#/$defs/...`` references still resolve."""
    defs: dict[str, Any] = {}
    options = []
    for t in tools:
        schema = dict(t["input_schema"])
        defs.update(schema.pop("$defs", {}))
        options.append(
            {
                "type": "object",
                "properties": {"tool": {"const": t["name"]}, "input": schema},
                "required": ["tool", "input"],
                "additionalProperties": False,
            }
        )
    return {"anyOf": options, "$defs": defs}


def _system(tools: list[dict[str, Any]], system: Any) -> str:
    text = system if isinstance(system, str) else "\n\n".join(b["text"] for b in system)
    menu = "\n".join(
        f'- "{t["name"]}": {t["description"]}\n  input schema: {json.dumps(t["input_schema"])}'
        for t in tools
    )
    return (
        f"{text}\n\n# How to answer\n\nReply with ONE JSON object and nothing else: "
        '{"tool": <name>, "input": <that tool\'s input>}. The tools:\n' + menu
    )


def _content_text(content: Any) -> str:
    """A message's content as plain text (tool results become labelled text)."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content:
        kind = b["type"] if isinstance(b, dict) else b.type
        if kind == "text":
            parts.append(b["text"] if isinstance(b, dict) else b.text)
        elif kind == "tool_use":
            parts.append(json.dumps({"tool": b.name, "input": b.input}))
        elif kind == "tool_result":
            prefix = "Error: " if b.get("is_error") else ""
            parts.append(f"{prefix}{b['content']}")
    return "\n\n".join(parts)


def to_openai(kwargs: dict[str, Any], model: str) -> dict[str, Any]:
    tools = kwargs["tools"]
    messages = [{"role": "system", "content": _system(tools, kwargs["system"])}]
    messages += [
        {"role": m["role"], "content": _content_text(m["content"])} for m in kwargs["messages"]
    ]
    return {
        "model": model,
        "messages": messages,
        "max_tokens": kwargs.get("max_tokens"),
        "temperature": 0.2,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": answer_schema(tools)},
        },
    }


def from_openai(body: dict[str, Any], turn: int) -> Response:
    choice = body["choices"][0]
    usage = body.get("usage") or {}
    tokens = Usage(usage.get("prompt_tokens", 0) or 0, usage.get("completion_tokens", 0) or 0)
    if choice.get("finish_reason") == "length":
        return Response([], "max_tokens", tokens)
    text = (choice.get("message") or {}).get("content") or ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # the repair loop asks again ("Answer by calling ...")
        return Response([Block("text", text=text)], "end_turn", tokens)
    if not isinstance(data, dict) or not isinstance(data.get("tool"), str):
        return Response([Block("text", text=text)], "end_turn", tokens)
    block = Block("tool_use", id=f"local_{turn}", name=data["tool"], input=data.get("input"))
    return Response([block], "tool_use", tokens)


def local_create(settings: Settings, client: httpx.Client | None = None) -> CreateMessage:
    model = settings.local_ai_model
    secret = settings.local_ai_api_key
    headers = {"Authorization": f"Bearer {secret.get_secret_value()}"} if secret else {}
    http = client or httpx.Client(
        base_url=settings.local_ai_base_url.rstrip("/") + "/",
        timeout=settings.local_ai_timeout_seconds,
        headers=headers,
    )
    turns = 0

    def create(**kwargs: Any) -> Any:
        nonlocal turns
        turns += 1
        try:
            r = http.post("chat/completions", json=to_openai(kwargs, model))
        except httpx.ConnectError as e:
            raise NotConfiguredError(
                f"Couldn't reach the local model server at {settings.local_ai_base_url}. "
                "Is it running (e.g. `ollama serve`)?"
            ) from e
        except httpx.TimeoutException as e:
            raise LocalBusyError("The local model took too long to answer.") from e
        if r.status_code == 404:
            raise NotConfiguredError(
                f"The local server has no model {model!r} (LOCAL_AI_MODEL); "
                f"e.g. `ollama pull {model}`."
            )
        if r.status_code >= 400:
            raise AiError(f"The local model server returned {r.status_code}: {r.text[:300]}")
        return from_openai(r.json(), turns)

    return create
