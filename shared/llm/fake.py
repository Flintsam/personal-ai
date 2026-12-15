"""In-memory fake LLM client for offline tests (zero network calls)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from shared.llm.client import LLMResult
from shared.llm.errors import (
    AuthError,
    BadReplyError,
    BudgetExceeded,
    ConfigError,
    CreditsError,
    LLMError,
    LLMTimeout,
    LLMUnavailable,
    MissingKeyError,
    RateLimitError,
    ServerError,
)

_ERROR_BY_KIND: dict[str, type[LLMError]] = {
    "config": ConfigError,
    "key": MissingKeyError,
    "auth": AuthError,
    "credits": CreditsError,
    "rate_limited": RateLimitError,
    "server": ServerError,
    "timeout": LLMTimeout,
    "unavailable": LLMUnavailable,
    "bad_reply": BadReplyError,
    "budget": BudgetExceeded,
}


class FakeLLM:
    """Scriptable fake matching LLMClient.complete and LLMClient.safe_complete."""

    def __init__(
        self,
        outcomes: Sequence[str | LLMResult | LLMError | type[LLMError]] = ("ok",),
        *,
        default_model: str = "fake/primary",
    ) -> None:
        if not outcomes:
            raise ValueError("FakeLLM requires at least one scripted outcome")
        self._outcomes = list(outcomes)
        self._default_model = default_model
        self._index = 0
        self.call_count = 0

    @staticmethod
    def error(kind: str, message: str | None = None) -> LLMError:
        """Build an LLMError instance for a given error kind name."""
        exc_cls = _ERROR_BY_KIND.get(kind)
        if exc_cls is None:
            raise ValueError(f"Unknown FakeLLM error kind: {kind!r}")
        return exc_cls(message or f"Simulated {kind} error")

    @staticmethod
    def fallback(text: str = "ok", model_used: str = "fake/fallback") -> LLMResult:
        """Build a successful LLMResult that indicates model fallback was used."""
        return LLMResult(
            ok=True,
            text=text,
            model_used=model_used,
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            fallback_used=True,
            latency_s=0.0,
        )

    def _next_outcome(self) -> str | LLMResult | LLMError | type[LLMError]:
        idx = min(self._index, len(self._outcomes) - 1)
        self._index += 1
        return self._outcomes[idx]

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> LLMResult:
        """Consume the next scripted outcome; raises LLMError for error outcomes."""
        _ = messages, max_tokens
        self.call_count += 1
        outcome = self._next_outcome()

        if isinstance(outcome, LLMError):
            raise outcome
        if isinstance(outcome, type) and issubclass(outcome, LLMError):
            raise outcome(f"Simulated {outcome.kind} error")
        if isinstance(outcome, LLMResult):
            return outcome
        if isinstance(outcome, str):
            if outcome in _ERROR_BY_KIND:
                raise self.error(outcome)
            return LLMResult(
                ok=True,
                text=outcome,
                model_used=self._default_model,
                prompt_tokens=1,
                completion_tokens=1,
                total_tokens=2,
                fallback_used=False,
                latency_s=0.0,
            )
        raise TypeError(f"Unsupported FakeLLM outcome: {type(outcome).__name__}")

    def safe_complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> LLMResult:
        """Like complete(), but converts any LLMError into LLMResult(ok=False, ...)."""
        try:
            return self.complete(messages, max_tokens=max_tokens)
        except LLMError as exc:
            return LLMResult(
                ok=False,
                latency_s=0.0,
                error_kind=exc.kind,
                error_message=str(exc),
            )
        except Exception as exc:
            return LLMResult(
                ok=False,
                latency_s=0.0,
                error_kind="internal",
                error_message=f"Unexpected {type(exc).__name__}",
            )
