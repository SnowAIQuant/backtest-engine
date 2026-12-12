"""The Anthropic client, wrapped so SDK errors become readable ``AiError``s."""

from __future__ import annotations

from typing import Any

import anthropic

from app.ai.service import AiError, CreateMessage, NotConfiguredError
from app.core.config import Settings

NO_CREDENTIALS = (
    "The AI assistant isn't set up on this server: set ANTHROPIC_API_KEY for the API service."
)


class BusyError(AiError):
    status = 503


def anthropic_create(settings: Settings) -> CreateMessage:
    """``client.beta.messages.create`` for the configured key (or the SDK's own lookup)."""
    secret = settings.anthropic_api_key
    key = (secret.get_secret_value() if secret else "").strip() or None  # "" = unset
    client = (
        anthropic.Anthropic(api_key=key, timeout=settings.ai_timeout_seconds, max_retries=2)
        if key
        else anthropic.Anthropic(timeout=settings.ai_timeout_seconds, max_retries=2)
    )
    model = settings.anthropic_model

    def create(**kwargs: Any) -> Any:
        try:
            return client.beta.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise NotConfiguredError("The AI service rejected the server's API key.") from e
        except anthropic.PermissionDeniedError as e:
            raise NotConfiguredError(f"The server's API key can't use {model}.") from e
        except anthropic.NotFoundError as e:
            raise NotConfiguredError(
                f"The AI model {model!r} wasn't found; check ANTHROPIC_MODEL."
            ) from e
        except anthropic.RateLimitError as e:
            raise BusyError("The AI service is busy. Try again in a minute.") from e
        except anthropic.BadRequestError as e:
            raise AiError(f"The AI service rejected the request: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise BusyError(
                f"The AI service had an error ({e.status_code}). Try again later."
            ) from e
        except anthropic.APIConnectionError as e:
            raise BusyError("Couldn't reach the AI service. Try again later.") from e
        except TypeError as e:  # raised by the SDK when it finds no credentials at all
            if "authentication" in str(e):
                raise NotConfiguredError(NO_CREDENTIALS) from e
            raise

    return create
