"""Configuration loading and API key resolution for shared LLM clients."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shared.llm.errors import ConfigError, MissingKeyError

_FORBIDDEN_SECRET_KEYS = {"api_key", "key", "token", "secret", "password"}


@dataclass(frozen=True)
class LLMConfig:
    """Validated non-secret settings loaded from a component's llm_config.json."""

    models: tuple[str, ...]
    api_key_env: str
    base_url: str = "https://openrouter.ai/api/v1"
    max_models_per_request: int = 3
    use_keyring: bool = False
    keyring_service: str = ""
    keyring_username: str = ""
    connect_timeout_s: float = 3.0
    read_timeout_s: float = 60.0
    max_tokens: int = 512
    daily_request_budget: int = 20
    max_retries: int = 2
    backoff_base_s: float = 1.0
    backoff_max_s: float = 20.0


def _as_int(raw: dict[str, Any], key: str, default: int, *, minimum: int = 0) -> int:
    value = raw.get(key, default)
    # Reject booleans because isinstance(True, int) is True in Python.
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"Config '{key}' must be an integer >= {minimum}")
    return value


def _as_float(
    raw: dict[str, Any], key: str, default: float, *, minimum: float = 0.0, allow_zero: bool = True
) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Config '{key}' must be a number")
    num = float(value)
    if num < minimum or (not allow_zero and num <= minimum):
        op = ">=" if allow_zero else ">"
        raise ConfigError(f"Config '{key}' must be {op} {minimum}")
    return num


def _as_str(raw: dict[str, Any], key: str, default: str = "") -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise ConfigError(f"Config '{key}' must be a string")
    return value.strip()


def load_config(path: str | Path) -> LLMConfig:
    """Load and validate llm_config.json without allowing embedded secrets."""
    cfg_path = Path(path)
    try:
        text = cfg_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(
            f"Missing config file '{cfg_path.name}'; copy base/llm_config.json.example "
            "to llm_config.json and edit it."
        ) from exc
    except OSError as exc:
        raise ConfigError(f"Could not read config file '{cfg_path.name}': {exc}") from exc

    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise ConfigError(
            f"Invalid JSON in '{cfg_path.name}'; compare against base/llm_config.json.example."
        ) from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"Config '{cfg_path.name}' must contain a JSON object")

    for forbidden in _FORBIDDEN_SECRET_KEYS:
        if forbidden in raw:
            raise ConfigError(
                f"Do not put '{forbidden}' in '{cfg_path.name}'; "
                "use api_key_env or keyring instead."
            )

    raw_models = raw.get("models")
    if (
        not isinstance(raw_models, list)
        or not raw_models
        or not all(isinstance(m, str) and m.strip() for m in raw_models)
    ):
        raise ConfigError("Config 'models' must be a non-empty list of model id strings")
    models = tuple(m.strip() for m in raw_models)

    base_url = _as_str(raw, "base_url", "https://openrouter.ai/api/v1").rstrip("/")
    if not base_url:
        raise ConfigError("Config 'base_url' must not be empty")

    use_keyring = raw.get("use_keyring", False)
    if not isinstance(use_keyring, bool):
        raise ConfigError("Config 'use_keyring' must be a boolean")

    api_key_env = _as_str(raw, "api_key_env", "")
    keyring_service = _as_str(raw, "keyring_service", "")
    keyring_username = _as_str(raw, "keyring_username", "")
    if not api_key_env and not (use_keyring and keyring_service and keyring_username):
        raise ConfigError(
            "Config must set 'api_key_env' (or enable 'use_keyring' with service and username)"
        )

    return LLMConfig(
        models=models,
        api_key_env=api_key_env,
        base_url=base_url,
        max_models_per_request=_as_int(raw, "max_models_per_request", 3, minimum=1),
        use_keyring=use_keyring,
        keyring_service=keyring_service,
        keyring_username=keyring_username,
        connect_timeout_s=_as_float(raw, "connect_timeout_s", 3.0, minimum=0.0, allow_zero=False),
        read_timeout_s=_as_float(raw, "read_timeout_s", 60.0, minimum=0.0, allow_zero=False),
        max_tokens=_as_int(raw, "max_tokens", 512, minimum=1),
        daily_request_budget=_as_int(raw, "daily_request_budget", 20, minimum=0),
        max_retries=_as_int(raw, "max_retries", 2, minimum=0),
        backoff_base_s=_as_float(raw, "backoff_base_s", 1.0, minimum=0.0, allow_zero=True),
        backoff_max_s=_as_float(raw, "backoff_max_s", 20.0, minimum=0.0, allow_zero=True),
    )


def resolve_api_key(config: LLMConfig) -> str:
    """Resolve the OpenRouter API key from environment or optional keyring."""
    if config.api_key_env:
        env_key = os.environ.get(config.api_key_env, "").strip()
        if env_key:
            return env_key

    if config.use_keyring and config.keyring_service and config.keyring_username:
        try:
            # Lazy import keeps keyring optional for users relying only on env vars.
            import keyring

            kr_key = keyring.get_password(config.keyring_service, config.keyring_username)
        except Exception:
            kr_key = None
        if isinstance(kr_key, str) and kr_key.strip():
            return kr_key.strip()

    env_hint = config.api_key_env or "<api_key_env>"
    raise MissingKeyError(
        f"API key not found; set environment variable '{env_hint}'"
        + (" or store it in keyring." if config.use_keyring else ".")
    )
