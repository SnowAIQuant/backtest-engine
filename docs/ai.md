# Natural-language strategies (`backend/app/ai/`)

`POST /ai/strategy-from-text` turns plain English into a strategy spec. The result is a
**proposal**: the UI shows it for review and the user must accept it. Nothing is saved or run
by this endpoint.

## Request and response

```json
{ "text": "add a 2% stop-loss", "current_spec": { … } }
```

- `text`: 3 to 4000 characters.
- `current_spec`: optional. When given, the model changes that spec instead of writing a new
  one. This is how follow-ups like "add a 2% stop-loss" work.

`200` with `status: "ok"` returns:

| Field | Contents |
|---|---|
| `spec` | A spec that passed the same checks as saving: schema, compiler, charges profile and instruments with data. `metadata.created_by` is `"ai"`. `metadata.version` is `current_spec`'s version, or 1. |
| `explanation` | The rules in plain English (what changed, for a follow-up) |
| `assumptions` | Choices the user didn't state, each with the spec `path` it concerns (`[]` = the whole strategy) |
| `unsupported` | Parts of the request the spec can't express, left out |
| `warnings` | Validation warnings |
| `model`, `attempts`, `request_id` | The model used, model calls including repairs, and the `ai_requests` row |

`200` with `status: "unsupported"` means nothing could be built (for example the strategy
needs news or fundamentals). `spec` is null, `explanation` says why, and `unsupported` lists
the parts.

**Errors:**

| Status | When |
|---|---|
| `422` | Still invalid after the repairs. `detail.errors` holds the last problems. Also returned when the model declined (refusal). |
| `429` | Over the per-user limits. The response has `Retry-After`. |
| `503` | No credentials, a key the service rejects, an unknown model, or the AI service busy or down. |
| `502` | Any other upstream failure. |

## How it works

1. **Prompt** (`prompt.py`). The system prompt is generated from the code:
   - the indicator registry (params, ranges, source/output, warm-up);
   - the operators;
   - the charges profiles;
   - the platform defaults: next-bar-open fills, the NSE session 09:15–15:30 IST, segments and
     shorting, stops, sizing, percent-as-percent.

   It also asks the model to list assumptions and unsupported parts. Today's date, the
   instruments with data (and their date coverage), the current spec and the request go in the
   user message, so the system prompt and tools stay byte-stable and are prompt-cached.
2. **Tools.** The model answers by calling one of two tools:
   - `submit_strategy`: `{spec, explanation, assumptions, unsupported}`. `spec`'s schema is the
     strategy spec JSON Schema (`build_schema()`).
   - `cannot_build`: `{reason, unsupported}`.

   The spec schema is recursive (condition trees), which strict structured outputs don't
   support, so the tool isn't `strict`. The output is validated with Pydantic and the full
   validator instead. Forced `tool_choice` isn't available on the current models, so
   `tool_choice` is `auto`; a prose answer gets one nudge.
3. **Repair** (`service.py`). A submitted spec runs through `validate_spec`. On errors, the
   problems ("path: message") go back as an error `tool_result`, up to `AI_MAX_REPAIRS` (2)
   times. After that the request fails with 422 and the last problems.
4. **Logging and limits** (`api/ai.py`). Every request is a row in `ai_requests`:
   - the prompt;
   - whether it modified a spec;
   - status, attempts;
   - each turn's text, tool input and the errors sent back;
   - token counts and duration.

   API keys and the system prompt aren't stored. The row is written before the model is
   called, so failed requests count towards `AI_REQUESTS_PER_HOUR` (20) and
   `AI_REQUESTS_PER_DAY` (100) per user.

## Configuration

| Variable | Default | |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | Without it, the SDK's own credential lookup is tried; with nothing, the endpoint returns 503 |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | |
| `AI_EFFORT` | `medium` | `low`…`max`; empty leaves it to the model |
| `AI_REFUSAL_FALLBACK` | `true` | Server-side fallback model if the model declines (beta `server-side-fallback-2026-07-01`). Turn it off for models that don't support it. |
| `AI_MAX_TOKENS`, `AI_TIMEOUT_SECONDS`, `AI_MAX_REPAIRS` | 16000, 180, 2 | |

## Tests

`tests/api/test_ai.py` mocks the API with real SDK response objects (`BetaMessage`). It covers:

- valid output, and what the model is sent;
- invalid then repaired (the errors come back as a tool result);
- an unknown instrument, repaired;
- an unsupported request, and a partly unsupported one;
- giving up after 2 repairs;
- follow-ups;
- prose nudges, refusals and service errors;
- the rate limit;
- the prompt covering the registry.
