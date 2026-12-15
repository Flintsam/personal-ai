"""Shared OpenRouter LLM client package."""

from __future__ import annotations

from shared.llm.budget import DailyBudget
from shared.llm.client import LLMClient, LLMResult
from shared.llm.config import LLMConfig, load_config, resolve_api_key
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
from shared.llm.fake import FakeLLM
from shared.llm.untrusted import wrap_untrusted

__all__ = [
    "AuthError",
    "BadReplyError",
    "BudgetExceeded",
    "ConfigError",
    "CreditsError",
    "DailyBudget",
    "FakeLLM",
    "LLMClient",
    "LLMConfig",
    "LLMError",
    "LLMResult",
    "LLMTimeout",
    "LLMUnavailable",
    "MissingKeyError",
    "RateLimitError",
    "ServerError",
    "load_config",
    "resolve_api_key",
    "wrap_untrusted",
]
