"""The one place that talks to the model provider (Anthropic Claude)."""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

import anthropic

from .config import settings
from .errors import ConfigError, ModelError

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_client: anthropic.Anthropic | None = None
_lock = threading.Lock()


def get_client() -> anthropic.Anthropic:
    global _client
    if settings.model_provider != "anthropic":
        raise ConfigError(
            f"MODEL_PROVIDER '{settings.model_provider}' isn't supported. Set MODEL_PROVIDER=anthropic."
        )
    with _lock:
        if _client is None:
            try:
                kwargs: dict[str, Any] = {"timeout": float(settings.request_timeout), "max_retries": 3}
                if settings.api_key:
                    kwargs["api_key"] = settings.api_key
                _client = anthropic.Anthropic(**kwargs)
            except Exception as exc:  # the SDK raises if it finds no credentials at all
                raise ConfigError(
                    "No Anthropic API key found. Set ANTHROPIC_API_KEY in source/.env "
                    "(see .env.example) or run `ant auth login`."
                ) from exc
    return _client


def call(
    *,
    system: str,
    messages: list[dict[str, Any]],
    effort: str,
    max_tokens: int = 32000,
    tools: list[dict[str, Any]] | None = None,
    output_schema: dict[str, Any] | None = None,
) -> Any:
    """Send one request and return the final Message. Raises ConfigError/ModelError."""
    client = get_client()
    output_config: dict[str, Any] = {"effort": effort}
    if output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}
    params: dict[str, Any] = {
        "model": settings.model_name,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
        "output_config": output_config,
    }
    if tools:
        params["tools"] = tools

    try:
        if settings.enable_refusal_fallback:
            with client.beta.messages.stream(betas=[FALLBACK_BETA], fallbacks="default", **params) as stream:
                message = stream.get_final_message()
        else:
            with client.messages.stream(**params) as stream:
                message = stream.get_final_message()
    except anthropic.AuthenticationError as exc:
        raise ConfigError("The Anthropic API key is missing or invalid. Check ANTHROPIC_API_KEY.") from exc
    except anthropic.PermissionDeniedError as exc:
        raise ConfigError(f"The API key can't use model '{settings.model_name}'.") from exc
    except anthropic.NotFoundError as exc:
        raise ConfigError(f"Model '{settings.model_name}' wasn't found. Check MODEL_NAME.") from exc
    except anthropic.BadRequestError as exc:
        raise ModelError(f"The model rejected the request: {exc.message}") from exc
    except anthropic.RateLimitError as exc:
        raise ModelError("Rate limit reached even after retries. Wait a minute and try again.") from exc
    except anthropic.APITimeoutError as exc:
        raise ModelError("The model took too long to respond. Try again.") from exc
    except anthropic.APIStatusError as exc:
        raise ModelError(f"Model service error ({exc.status_code}). Try again later.") from exc
    except anthropic.APIConnectionError as exc:
        raise ModelError("Can't reach the Anthropic API. Check your internet connection.") from exc
    except TypeError as exc:
        if "authentication" in str(exc).lower():  # the SDK found no credentials at all
            raise ConfigError(
                "No Anthropic API key found. Set ANTHROPIC_API_KEY in source/.env "
                "(see .env.example) or run `ant auth login`."
            ) from exc
        raise

    log.debug("model=%s stop=%s usage=%s", message.model, message.stop_reason, message.usage)
    if message.stop_reason == "refusal":
        raise ModelError("The model declined to process this request.")
    if message.stop_reason == "max_tokens":
        raise ModelError("The model's answer was cut off (max_tokens reached).")
    return message


def text_of(message: Any) -> str:
    return "".join(b.text for b in message.content if getattr(b, "type", None) == "text")


def json_of(message: Any) -> dict[str, Any]:
    text = text_of(message).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelError("The model returned output that isn't valid JSON.") from exc
