"""OpenRouter HTTP chat-completions client with retries, budget, and privacy-safe logging."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from shared.llm.budget import DailyBudget
from shared.llm.config import LLMConfig, resolve_api_key
from shared.llm.errors import (
    AuthError,
    BadReplyError,
    CreditsError,
    LLMError,
    LLMTimeout,
    LLMUnavailable,
    RateLimitError,
    ServerError,
)

# Library logger only; callers/apps decide whether to attach handlers.
_LOGGER = logging.getLogger("llm")


@dataclass(frozen=True)
class LLMResult:
    """Structured outcome returned by LLMClient.complete / safe_complete."""

    ok: bool
    text: str = ""
    model_used: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    fallback_used: bool = False
    latency_s: float = 0.0
    error_kind: str | None = None
    error_message: str | None = None


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    return seconds if seconds > 0 else None


def _extract_token_int(usage: dict[str, Any], key: str) -> int | None:
    value = usage.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _parse_reply(data: Any, primary_model: str) -> tuple[str, str | None, int | None, int | None, int | None, bool]:
    if not isinstance(data, dict):
        raise BadReplyError("Response JSON must be an object")

    # OpenRouter can return HTTP 200 with a top-level error object on upstream failure.
    if data.get("error"):
        raise BadReplyError("Provider returned an error object in HTTP 200 response")

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise BadReplyError("Response JSON missing choices[0]")

    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise BadReplyError("Response JSON missing choices[0].message")

    content = message.get("content")
    if not isinstance(content, str) or not content:
        raise BadReplyError("Response JSON missing choices[0].message.content text")

    raw_model = data.get("model")
    model_used = raw_model if isinstance(raw_model, str) and raw_model else None
    fallback_used = bool(model_used is not None and model_used != primary_model)

    usage = data.get("usage")
    if isinstance(usage, dict):
        prompt_tokens = _extract_token_int(usage, "prompt_tokens")
        completion_tokens = _extract_token_int(usage, "completion_tokens")
        total_tokens = _extract_token_int(usage, "total_tokens")
    else:
        prompt_tokens = None
        completion_tokens = None
        total_tokens = None

    return content, model_used, prompt_tokens, completion_tokens, total_tokens, fallback_used


class LLMClient:
    """Shared OpenRouter chat-completions client with daily budget and retry handling."""

    def __init__(
        self,
        config: LLMConfig,
        usage_path: str | Path,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rng: Callable[[], float] = random.random,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._budget = DailyBudget(usage_path, config.daily_request_budget, now=now)
        self._transport = transport
        self._sleep = sleep
        self._rng = rng

    @property
    def budget(self) -> DailyBudget:
        return self._budget

    def _compute_backoff(self, attempt: int, retry_after_header: str | None) -> float:
        exp = self._config.backoff_base_s * (2 ** attempt)
        jitter = max(0.0, float(self._rng())) * self._config.backoff_base_s
        delay = exp + jitter
        retry_after = _parse_retry_after(retry_after_header)
        if retry_after is not None:
            delay = max(delay, retry_after)
        return min(delay, self._config.backoff_max_s)

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> LLMResult:
        """Send a chat completion request; raises typed LLMError subclasses on failure."""
        self._budget.check()
        api_key = resolve_api_key(self._config)

        models_to_send = list(self._config.models[: self._config.max_models_per_request])
        primary_model = models_to_send[0]
        url = f"{self._config.base_url}/chat/completions"
        payload = {
            "models": models_to_send,
            "messages": messages,
            "max_tokens": max_tokens if max_tokens is not None else self._config.max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            self._config.read_timeout_s,
            connect=self._config.connect_timeout_s,
        )

        start = time.monotonic()
        # trust_env=True is intentional here: cloud calls may use system proxy settings.
        with httpx.Client(timeout=timeout, trust_env=True, transport=self._transport) as http:
            for attempt in range(self._config.max_retries + 1):
                # Re-check before every HTTP attempt so retries cannot exceed the daily cap.
                self._budget.check()
                attempt_start = time.monotonic()

                try:
                    response = http.post(url, json=payload, headers=headers)
                except httpx.ConnectTimeout as exc:
                    # A connect timeout means we never reached OpenRouter (blackholed or
                    # very bad network), so report "unavailable" like any offline case.
                    latency = round(time.monotonic() - attempt_start, 4)
                    _LOGGER.warning("llm_connect_timeout model=%s latency_s=%.3f", primary_model, latency)
                    raise LLMUnavailable("Timed out connecting to OpenRouter (network unavailable)") from exc
                except httpx.TimeoutException as exc:
                    # Read timeouts reached the server and count toward OpenRouter's daily cap.
                    self._budget.record()
                    latency = round(time.monotonic() - attempt_start, 4)
                    _LOGGER.warning("llm_read_timeout model=%s latency_s=%.3f", primary_model, latency)
                    raise LLMTimeout("Timed out waiting for OpenRouter reply") from exc
                except httpx.RequestError as exc:
                    latency = round(time.monotonic() - attempt_start, 4)
                    _LOGGER.warning("llm_unavailable model=%s latency_s=%.3f", primary_model, latency)
                    raise LLMUnavailable("Could not reach OpenRouter (network unavailable)") from exc

                # Any HTTP response means the attempt reached the server and counts against the cap.
                self._budget.record()
                status = response.status_code
                attempt_latency = round(time.monotonic() - attempt_start, 4)

                if status in (401, 403):
                    _LOGGER.warning("llm_auth_error model=%s status=%s latency_s=%.3f", primary_model, status, attempt_latency)
                    raise AuthError(f"OpenRouter authentication failed (HTTP {status})")

                if status == 402:
                    _LOGGER.warning("llm_credits_error model=%s status=%s latency_s=%.3f", primary_model, status, attempt_latency)
                    raise CreditsError("OpenRouter credits exhausted or negative balance (HTTP 402)")

                if status == 429 or 500 <= status < 600:
                    if attempt < self._config.max_retries:
                        retry_num = attempt + 1
                        delay = self._compute_backoff(attempt, response.headers.get("Retry-After"))
                        _LOGGER.warning(
                            "llm_retry model=%s status=%s retry=%s latency_s=%.3f",
                            primary_model,
                            status,
                            retry_num,
                            attempt_latency,
                        )
                        self._sleep(delay)
                        continue
                    _LOGGER.warning("llm_exhausted model=%s status=%s latency_s=%.3f", primary_model, status, attempt_latency)
                    if status == 429:
                        raise RateLimitError("OpenRouter rate limit exceeded (HTTP 429)")
                    raise ServerError(f"OpenRouter server error (HTTP {status})")

                if not (200 <= status < 300):
                    _LOGGER.warning("llm_bad_status model=%s status=%s latency_s=%.3f", primary_model, status, attempt_latency)
                    raise BadReplyError(f"Unexpected HTTP status {status}")

                try:
                    data = response.json()
                except ValueError as exc:
                    _LOGGER.warning("llm_bad_json model=%s status=%s latency_s=%.3f", primary_model, status, attempt_latency)
                    raise BadReplyError("Response body is not valid JSON") from exc

                text, model_used, p_tok, c_tok, t_tok, fallback_used = _parse_reply(data, primary_model)
                total_latency = round(time.monotonic() - start, 4)
                _LOGGER.info(
                    "llm_ok model=%s status=%s latency_s=%.3f prompt_tokens=%s completion_tokens=%s total_tokens=%s",
                    model_used or primary_model,
                    status,
                    total_latency,
                    p_tok,
                    c_tok,
                    t_tok,
                )
                return LLMResult(
                    ok=True,
                    text=text,
                    model_used=model_used,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    fallback_used=fallback_used,
                    latency_s=total_latency,
                )

        raise ServerError("OpenRouter request failed after retries")

    def safe_complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> LLMResult:
        """Like complete(), but never raises; failures return LLMResult(ok=False, ...)."""
        start = time.monotonic()
        try:
            return self.complete(messages, max_tokens=max_tokens)
        except LLMError as exc:
            return LLMResult(
                ok=False,
                latency_s=round(time.monotonic() - start, 4),
                error_kind=exc.kind,
                error_message=str(exc),
            )
        except Exception as exc:
            return LLMResult(
                ok=False,
                latency_s=round(time.monotonic() - start, 4),
                error_kind="internal",
                error_message=f"Unexpected {type(exc).__name__}",
            )
