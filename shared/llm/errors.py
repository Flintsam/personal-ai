"""Typed exceptions for the shared LLM client."""

from __future__ import annotations


class LLMError(Exception):
    """Base error for all shared LLM client failures."""

    kind: str = "llm"

    def __init__(self, message: str = "") -> None:
        super().__init__(message)


class ConfigError(LLMError):
    """Raised when llm_config.json is missing, unreadable, or invalid."""

    kind = "config"


class MissingKeyError(LLMError):
    """Raised before network calls when no API key is found in env or keyring."""

    kind = "key"


class AuthError(LLMError):
    """Raised on HTTP 401/403 authentication or permission failures (not retried)."""

    kind = "auth"


class CreditsError(LLMError):
    """Raised on HTTP 402 insufficient credits or negative balance (not retried)."""

    kind = "credits"


class RateLimitError(LLMError):
    """Raised when HTTP 429 persists after all retries are exhausted."""

    kind = "rate_limited"


class ServerError(LLMError):
    """Raised when HTTP 5xx persists after all retries are exhausted."""

    kind = "server"


class LLMTimeout(LLMError):
    """Raised when a connect or read timeout occurs (not retried)."""

    kind = "timeout"


class LLMUnavailable(LLMError):
    """Raised when network/DNS/connect failure prevents reaching the provider."""

    kind = "unavailable"


class BadReplyError(LLMError):
    """Raised when the response payload is malformed or contains an error object."""

    kind = "bad_reply"


class BudgetExceeded(LLMError):
    """Raised when the component's daily UTC request budget is exhausted."""

    kind = "budget"
