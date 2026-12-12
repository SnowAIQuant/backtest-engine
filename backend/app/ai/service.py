"""Natural language -> strategy spec, with validation and repair turns.

The model must answer through one of two tools (see ``prompt.py``). A submitted spec goes
through the same checks as saving (``validate_spec``); if it fails, the problems go back to
the model as the tool result, up to ``ai_max_repairs`` times. Nothing here runs a backtest.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.ai.prompt import CANNOT, SUBMIT, system_prompt, tools, user_message
from app.api.validation import Path, Report, format_location, parse_location
from app.core.config import Settings

log = logging.getLogger(__name__)

CreateMessage = Callable[..., Any]
"""``client.beta.messages.create`` (or a fake in tests)."""

Validate = Callable[[dict[str, Any]], Report]

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AiError(Exception):
    """A request that can't produce a spec; ``status`` is the HTTP status to return."""

    status = 502
    outcome = "error"

    def __init__(self, message: str, problems: list[tuple[Path, str]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.problems = problems or []


class NotConfiguredError(AiError):
    status = 503


class RefusedError(AiError):
    status = 422
    outcome = "refused"


class StillInvalidError(AiError):
    status = 422
    outcome = "invalid"


@dataclass
class Outcome:
    status: Literal["ok", "unsupported"]
    spec: dict[str, Any] | None
    explanation: str
    assumptions: list[tuple[Path, str]]
    unsupported: list[str]
    warnings: list[tuple[Path, str]] = field(default_factory=list)


@dataclass
class Trace:
    """What happened, for the ai_requests log (filled in even when the request fails)."""

    attempts: int = 0
    turns: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def _request(settings: Settings, messages: list[dict[str, Any]]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "model": settings.anthropic_model,
        "max_tokens": settings.ai_max_tokens,
        # tools render before system, so one breakpoint here caches both
        "system": [
            {"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}
        ],
        "tools": tools(),
        "tool_choice": {"type": "auto"},
        "thinking": {"type": "adaptive"},
        "messages": messages,
    }
    if settings.ai_effort:
        kwargs["output_config"] = {"effort": settings.ai_effort}
    if settings.ai_refusal_fallback:
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"
    return kwargs


def _count(trace: Trace, response: Any) -> None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return
    trace.input_tokens += (
        (usage.input_tokens or 0)
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
    )
    trace.output_tokens += usage.output_tokens or 0


def _stamp(spec: dict[str, Any], current: dict[str, Any] | None) -> dict[str, Any]:
    """The server owns metadata.version and created_by."""
    metadata = spec.get("metadata")
    if not isinstance(metadata, dict):
        return spec
    version = 1
    if current and isinstance(current.get("metadata"), dict):
        v = current["metadata"].get("version")
        version = v if isinstance(v, int) and v >= 1 else 1
    return {**spec, "metadata": {**metadata, "version": version, "created_by": "ai"}}


def _assumptions(raw: Any) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip():
            location = item.get("location")
            path = parse_location(location) if isinstance(location, str) else []
            out.append((path, item["text"].strip()))
        elif isinstance(item, str) and item.strip():
            out.append(([], item.strip()))
    return out


def _strings(raw: Any) -> list[str]:
    return (
        [s.strip() for s in raw if isinstance(s, str) and s.strip()]
        if isinstance(raw, list)
        else []
    )


def _rejection(problems: list[tuple[Path, str]]) -> str:
    lines = "\n".join(f"- {format_location(p) or '(spec)'}: {m}" for p, m in problems)
    return (
        "The spec was rejected:\n"
        f"{lines}\n"
        f"Fix these problems and call {SUBMIT} again with the whole corrected spec."
    )


def strategy_from_text(
    text: str,
    current: dict[str, Any] | None,
    *,
    create: CreateMessage,
    validate: Validate,
    settings: Settings,
    instruments: list[str],
    today: str,
    trace: Trace,
) -> Outcome:
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": user_message(text, current, instruments, today)}
    ]
    problems: list[tuple[Path, str]] = []
    for attempt in range(1, settings.ai_max_repairs + 2):
        trace.attempts = attempt
        response = create(**_request(settings, messages))
        _count(trace, response)
        blocks = list(response.content)
        calls = [b for b in blocks if getattr(b, "type", None) == "tool_use"]
        texts = [b.text for b in blocks if getattr(b, "type", None) == "text"]
        turn: dict[str, Any] = {"attempt": attempt, "stop_reason": response.stop_reason}
        if texts:
            turn["text"] = "\n".join(texts)
        trace.turns.append(turn)
        log.info(
            "ai turn %d: stop=%s tools=%s", attempt, response.stop_reason, [c.name for c in calls]
        )

        if response.stop_reason == "refusal":
            raise RefusedError(
                "The AI declined this request. Try describing the strategy differently."
            )
        if response.stop_reason == "max_tokens":
            raise AiError("The AI's answer was cut off before it finished. Try a shorter request.")

        messages.append({"role": "assistant", "content": blocks})
        call = next((c for c in calls if c.name in (SUBMIT, CANNOT)), None)
        if call is None:
            turn["error"] = "no tool call"
            messages.append(
                {"role": "user", "content": f"Answer by calling {SUBMIT} or {CANNOT}."}
                if not calls
                else {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": c.id,
                            "is_error": True,
                            "content": f"Unknown tool. Call {SUBMIT} or {CANNOT}.",
                        }
                        for c in calls
                    ],
                }
            )
            continue

        data = call.input if isinstance(call.input, dict) else {}
        turn["tool"] = call.name
        turn["input"] = data
        if call.name == CANNOT:
            reason = data.get("reason")
            return Outcome(
                status="unsupported",
                spec=None,
                explanation=reason.strip() if isinstance(reason, str) else "",
                assumptions=[],
                unsupported=_strings(data.get("unsupported")),
            )

        spec = data.get("spec")
        if isinstance(spec, dict):
            spec = _stamp(spec, current)
            report = validate(spec)
            problems = list(report.errors)
        else:
            report = None
            problems = [([], "spec must be a JSON object")]
        if not problems and report is not None:
            explanation = data.get("explanation")
            return Outcome(
                status="ok",
                spec=spec,
                explanation=explanation.strip() if isinstance(explanation, str) else "",
                assumptions=_assumptions(data.get("assumptions")),
                unsupported=_strings(data.get("unsupported")),
                warnings=list(report.warnings),
            )
        turn["errors"] = [f"{format_location(p) or '(spec)'}: {m}" for p, m in problems]
        others = [c for c in calls if c is not call]
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "is_error": True,
                        "content": _rejection(problems),
                    },
                    *(
                        {
                            "type": "tool_result",
                            "tool_use_id": c.id,
                            "is_error": True,
                            "content": "Ignored: only one tool call is used.",
                        }
                        for c in others
                    ),
                ],
            }
        )

    raise StillInvalidError(
        f"The AI couldn't produce a valid strategy after {trace.attempts} attempts. "
        "Try rephrasing, or build it in the Rules tab.",
        problems,
    )
