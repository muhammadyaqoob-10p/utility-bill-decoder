"""The one place that talks to a model provider.

Three providers are supported, chosen with MODEL_PROVIDER:
- anthropic: Claude through the Anthropic Messages API (default, most accurate)
- openrouter: any OpenRouter vision model, e.g. free ':free' models for testing
- ollama: a local vision model served by Ollama (free, slower, less accurate)

Callers always pass and receive Anthropic-shaped messages and content blocks;
the other paths convert to and from their chat formats.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from types import SimpleNamespace
from typing import Any

import anthropic

from .config import settings
from .errors import ConfigError, ModelError

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_client: anthropic.Anthropic | None = None
_lock = threading.Lock()


def call(
    *,
    system: str,
    messages: list[dict[str, Any]],
    effort: str,
    max_tokens: int = 32000,
    tools: list[dict[str, Any]] | None = None,
    output_schema: dict[str, Any] | None = None,
) -> Any:
    """Send one request and return the final message. Raises ConfigError/ModelError.

    The result has `.content` (blocks with `.type` of "text" or "tool_use") and
    `.stop_reason` ("end_turn", "tool_use", ...), whichever provider is used.
    """
    if settings.model_provider == "anthropic":
        return _call_anthropic(system, messages, effort, max_tokens, tools, output_schema)
    if settings.model_provider == "ollama":
        return _call_ollama(system, messages, tools, output_schema)
    if settings.model_provider == "openrouter":
        return _call_openrouter(system, messages, max_tokens, output_schema)
    raise ConfigError(
        f"MODEL_PROVIDER '{settings.model_provider}' isn't supported. Use 'anthropic', 'openrouter' or 'ollama'."
    )


def text_of(message: Any) -> str:
    return "".join(b.text for b in message.content if getattr(b, "type", None) == "text")


def json_of(message: Any) -> dict[str, Any]:
    """Parse the JSON object in a reply. Tolerates code fences and stray text around it."""
    text = text_of(message).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    candidates = [text]
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fenced:
        candidates.append(fenced.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ModelError("The model returned output that isn't valid JSON.")


# --------------------------------------------------------------------- Anthropic


def get_client() -> anthropic.Anthropic:
    global _client
    with _lock:
        if _client is None:
            try:
                kwargs: dict[str, Any] = {"timeout": float(settings.request_timeout), "max_retries": 3}
                if settings.api_key:
                    kwargs["api_key"] = settings.api_key
                _client = anthropic.Anthropic(**kwargs)
            except Exception as exc:  # the SDK raises if it finds no credentials at all
                raise ConfigError(_NO_KEY) from exc
    return _client


_NO_KEY = (
    "No Anthropic API key found. Set ANTHROPIC_API_KEY in source/.env (see .env.example), "
    "run `ant auth login`, or set MODEL_PROVIDER=ollama to use a local model."
)


def _call_anthropic(system, messages, effort, max_tokens, tools, output_schema) -> Any:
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
            raise ConfigError(_NO_KEY) from exc
        raise

    log.debug("model=%s stop=%s usage=%s", message.model, message.stop_reason, message.usage)
    if message.stop_reason == "refusal":
        raise ModelError("The model declined to process this request.")
    if message.stop_reason == "max_tokens":
        raise ModelError("The model's answer was cut off (max_tokens reached).")
    return message


# --------------------------------------------------------------------- OpenRouter

_RATE_LIMIT_WAITS = (15, 30, 60)  # seconds; free models share a busy upstream pool


def _openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic-shaped messages (text and image blocks) to OpenAI chat format."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for msg in messages:
        content = msg["content"]
        if isinstance(content, str):
            out.append({"role": msg["role"], "content": content})
            continue
        parts: list[dict[str, Any]] = []
        for block in content:
            kind = block["type"] if isinstance(block, dict) else getattr(block, "type", None)
            if kind == "text":
                parts.append({"type": "text", "text": block["text"] if isinstance(block, dict) else block.text})
            elif kind == "image":
                src = block["source"]
                parts.append(
                    {"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}}
                )
        if msg["role"] == "assistant":
            out.append({"role": "assistant", "content": "\n\n".join(p["text"] for p in parts if p["type"] == "text")})
        elif parts:
            out.append({"role": msg["role"], "content": parts})
    return out


def _post_openrouter(payload: dict[str, Any]) -> dict[str, Any]:
    if not settings.openrouter_api_key:
        raise ConfigError("No OpenRouter key found. Set OPENROUTER_API_KEY in source/.env.")
    request = urllib.request.Request(
        settings.openrouter_base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "X-Title": "Utility Bill Decoder",
        },
    )
    for attempt, wait in enumerate((*_RATE_LIMIT_WAITS, None)):
        try:
            with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code == 401:
                raise ConfigError("The OpenRouter key is missing or invalid. Check OPENROUTER_API_KEY.") from exc
            if exc.code == 402:
                raise ConfigError(
                    f"OpenRouter has no credit for '{settings.model_name}'. Use a ':free' model or add credit."
                ) from exc
            if exc.code == 404:
                raise ConfigError(f"OpenRouter model '{settings.model_name}' wasn't found. Check MODEL_NAME.") from exc
            if exc.code == 429 and wait is not None:
                log.warning("OpenRouter rate-limited (attempt %d); waiting %ss", attempt + 1, wait)
                time.sleep(wait)
                continue
            if exc.code == 429:
                raise ModelError(
                    "OpenRouter rate limit reached. Free models allow 50 requests a day and are often busy; "
                    "try again later or switch MODEL_NAME to another ':free' vision model."
                ) from exc
            raise ModelError(f"OpenRouter error ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise ModelError("Can't reach OpenRouter. Check your internet connection.") from exc
        except TimeoutError as exc:
            raise ModelError(f"OpenRouter took longer than {settings.request_timeout}s. Try again.") from exc
        if "error" in data:  # some upstream errors arrive with HTTP 200
            err = data["error"]
            if err.get("code") == 429 and wait is not None:
                time.sleep(wait)
                continue
            raise ModelError(f"OpenRouter error: {err.get('message', err)}")
        return data
    raise ModelError("OpenRouter kept rate-limiting the request.")  # not reached


def _call_openrouter(system, messages, max_tokens, output_schema) -> Any:
    converted = _openai_messages(system, messages)
    if output_schema is not None:
        # Free models rarely support response_format, so ask for the schema in words and parse with json_of().
        note = "Return only one JSON object (no prose, no code fence) that matches this JSON schema:\n" + json.dumps(
            output_schema
        )
        last = converted[-1]
        if isinstance(last["content"], list):
            last["content"].append({"type": "text", "text": note})
        else:
            last["content"] = f"{last['content']}\n\n{note}"
    data = _post_openrouter(
        {"model": settings.model_name, "messages": converted, "temperature": 0, "max_tokens": max_tokens}
    )
    choice = (data.get("choices") or [{}])[0]
    text = (choice.get("message") or {}).get("content") or ""
    if choice.get("finish_reason") == "length":
        raise ModelError("The model's answer was cut off (max_tokens reached).")
    if not text.strip():
        raise ModelError("OpenRouter returned an empty answer. Try again or use another ':free' vision model.")
    log.debug("openrouter model=%s usage=%s", data.get("model"), data.get("usage"))
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn", model=data.get("model")
    )


# --------------------------------------------------------------------- Ollama


def _ollama_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic-shaped messages to Ollama /api/chat messages."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for msg in messages:
        content = msg["content"]
        if isinstance(content, str):
            out.append({"role": msg["role"], "content": content})
            continue
        texts, images, tool_calls = [], [], []
        for block in content:
            kind = block["type"] if isinstance(block, dict) else getattr(block, "type", None)
            if kind == "text":
                texts.append(block["text"] if isinstance(block, dict) else block.text)
            elif kind == "image":
                images.append(block["source"]["data"])
            elif kind == "tool_use":
                tool_calls.append({"function": {"name": block.name, "arguments": block.input}})
            elif kind == "tool_result":
                out.append({"role": "tool", "content": str(block["content"])})
        if texts or images or tool_calls:
            entry: dict[str, Any] = {"role": msg["role"], "content": "\n\n".join(texts)}
            if images:
                entry["images"] = images
            if tool_calls:
                entry["tool_calls"] = tool_calls
            out.append(entry)
    return out


def _ollama_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]},
        }
        for t in tools
    ]


class OllamaTimeout(ModelError):
    """Not retried: a second attempt would take just as long."""


def _post_ollama(payload: dict[str, Any]) -> dict[str, Any]:
    url = settings.ollama_host.rstrip("/") + "/api/chat"
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if exc.code == 404 and "not found" in detail.lower():
            raise ConfigError(
                f"Ollama model '{settings.model_name}' isn't installed. Run: ollama pull {settings.model_name}"
            ) from exc
        raise ModelError(f"Ollama error ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise ConfigError(
            f"Can't reach Ollama at {settings.ollama_host}. Start the Ollama app or run `ollama serve`."
        ) from exc
    except TimeoutError as exc:
        raise OllamaTimeout(
            f"Ollama took longer than {settings.request_timeout}s. Raise REQUEST_TIMEOUT or use a smaller image."
        ) from exc
    except (ConnectionError, http.client.HTTPException) as exc:
        raise ModelError(
            f"Ollama closed the connection ({type(exc).__name__}). It may have run out of memory."
        ) from exc


def _call_ollama(system, messages, tools, output_schema) -> Any:
    payload: dict[str, Any] = {
        "model": settings.model_name,
        "messages": _ollama_messages(system, messages),
        "stream": False,
        "think": False,
        # num_predict stops a model stuck repeating itself instead of running until the timeout.
        "options": {"temperature": 0, "num_ctx": settings.ollama_num_ctx, "num_predict": 4096},
    }
    if tools:
        # Ollama can't constrain the output format and offer tools in the same request;
        # json_of() pulls the JSON out of the final reply instead.
        payload["tools"] = _ollama_tools(tools)
    elif output_schema is not None:
        payload["format"] = output_schema

    try:
        data = _post_ollama(payload)
    except OllamaTimeout:
        raise
    except ModelError as first:
        log.warning("Ollama request failed, retrying once: %s", first)
        if "format" in payload and "closed the connection" not in str(first):
            payload["format"] = "json"  # older Ollama builds reject some schema features
        data = _post_ollama(payload)

    reply = data.get("message") or {}
    blocks: list[Any] = []
    if reply.get("content"):
        blocks.append(SimpleNamespace(type="text", text=reply["content"]))
    for tc in reply.get("tool_calls") or []:
        fn = tc.get("function", {})
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        blocks.append(
            SimpleNamespace(type="tool_use", id=f"call_{uuid.uuid4().hex[:12]}", name=fn.get("name"), input=args)
        )

    stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    if not blocks and reply.get("thinking"):
        # "thinking" builds (e.g. qwen3-vl:8b) ignore think=false and spend the whole budget reasoning.
        raise ConfigError(
            f"'{settings.model_name}' is a thinking model and returned only its reasoning, no answer. "
            "Use an instruct build instead, e.g. MODEL_NAME=qwen3-vl:8b-instruct (ollama pull qwen3-vl:8b-instruct)."
        )
    if data.get("done_reason") == "length":
        raise ModelError("The local model's answer was cut off. Raise OLLAMA_NUM_CTX.")
    log.debug("ollama model=%s stop=%s eval_count=%s", settings.model_name, stop, data.get("eval_count"))
    return SimpleNamespace(content=blocks, stop_reason=stop, model=settings.model_name)
