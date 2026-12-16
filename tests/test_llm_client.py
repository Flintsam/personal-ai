"""Offline unit tests for shared.llm.client and shared.llm.fake using MockTransport."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest

from shared.llm import (
    AuthError,
    BadReplyError,
    CreditsError,
    FakeLLM,
    LLMClient,
    LLMConfig,
    LLMTimeout,
    LLMUnavailable,
    MissingKeyError,
    RateLimitError,
    ServerError,
)

TEST_KEY = "sk-or-test-secret-key-987654"


def _make_config(**overrides) -> LLMConfig:
    defaults = dict(
        models=("primary/model:free", "backup/model:free", "openrouter/free"),
        api_key_env="TEST_OPENROUTER_KEY",
        max_models_per_request=3,
        daily_request_budget=20,
        max_retries=2,
        backoff_base_s=1.0,
        backoff_max_s=5.0,
    )
    defaults.update(overrides)
    return LLMConfig(**defaults)


def _ok_payload(model: str = "primary/model:free", content: str = "Hello user") -> dict:
    return {
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def test_complete_success_and_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    seen_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        assert request.headers["Authorization"] == f"Bearer {TEST_KEY}"
        if len(seen_bodies) == 1:
            return httpx.Response(200, json=_ok_payload(model="primary/model:free"))
        return httpx.Response(200, json=_ok_payload(model="backup/model:free"))

    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )

    first = client.complete([{"role": "user", "content": "hi"}], max_tokens=32)
    assert first.ok is True
    assert first.text == "Hello user"
    assert first.model_used == "primary/model:free"
    assert first.fallback_used is False
    assert (first.prompt_tokens, first.completion_tokens, first.total_tokens) == (10, 5, 15)
    assert seen_bodies[0]["models"] == ["primary/model:free", "backup/model:free", "openrouter/free"]
    assert seen_bodies[0]["max_tokens"] == 32

    second = client.complete([{"role": "user", "content": "hi again"}])
    assert second.ok is True
    assert second.model_used == "backup/model:free"
    assert second.fallback_used is True


@pytest.mark.parametrize(
    ("status_code", "expected_exc"),
    [
        (401, AuthError),
        (403, AuthError),
        (402, CreditsError),
    ],
)
def test_auth_and_credits_do_not_retry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status_code: int, expected_exc: type[Exception]
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, json={"error": {"message": "nope"}})

    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(expected_exc):
        client.complete([{"role": "user", "content": "hi"}])
    assert calls == 1


def test_429_then_success_and_retry_after_capped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    calls = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "999"}, json={"error": "slow down"})
        return httpx.Response(200, json=_ok_payload())

    client = LLMClient(
        _make_config(backoff_max_s=4.5),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=sleeps.append,
        rng=lambda: 0.5,
    )
    res = client.complete([{"role": "user", "content": "hi"}])
    assert res.ok is True
    assert calls == 2
    assert sleeps == [4.5]


@pytest.mark.parametrize(
    ("status_code", "expected_exc"),
    [
        (429, RateLimitError),
        (500, ServerError),
        (503, ServerError),
    ],
)
def test_429_and_5xx_exhausted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status_code: int, expected_exc: type[Exception]
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, json={"error": "busy"})

    client = LLMClient(
        _make_config(max_retries=2),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
        rng=lambda: 0.0,
    )
    with pytest.raises(expected_exc):
        client.complete([{"role": "user", "content": "hi"}])
    assert calls == 3


@pytest.mark.parametrize(
    ("exc_factory", "expected_exc"),
    [
        (lambda req: httpx.ReadTimeout("read timeout", request=req), LLMTimeout),
        (lambda req: httpx.ConnectTimeout("connect timeout", request=req), LLMUnavailable),
        (lambda req: httpx.ConnectError("network down", request=req), LLMUnavailable),
    ],
)
def test_network_and_timeout_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, exc_factory, expected_exc: type[Exception]
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise exc_factory(request)

    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(expected_exc):
        client.complete([{"role": "user", "content": "hi"}])
    assert calls == 1


@pytest.mark.parametrize(
    "response_kwargs",
    [
        {"content": b"not-json", "headers": {"Content-Type": "application/json"}},
        {"json": {"model": "primary/model:free", "choices": []}},
        {"json": {"model": "primary/model:free", "error": {"message": "upstream fail"}}},
    ],
)
def test_bad_replies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, response_kwargs: dict
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, **response_kwargs)

    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(BadReplyError):
        client.complete([{"role": "user", "content": "hi"}])


def test_safe_complete_never_raises_and_missing_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TEST_OPENROUTER_KEY", raising=False)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_ok_payload())

    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(MissingKeyError) as exc_info:
        client.complete([{"role": "user", "content": "hi"}])
    assert TEST_KEY not in str(exc_info.value)
    assert calls == 0

    safe_res = client.safe_complete([{"role": "user", "content": "hi"}])
    assert safe_res.ok is False
    assert safe_res.error_kind == "key"
    assert calls == 0

    # Unexpected non-LLMError is also converted safely.
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)

    def exploding_handler(_request: httpx.Request) -> httpx.Response:
        raise RuntimeError("boom")

    exploding_client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(exploding_handler),
    )
    res2 = exploding_client.safe_complete([{"role": "user", "content": "hi"}])
    assert res2.ok is False
    assert res2.error_kind == "internal"


def test_privacy_key_prompt_and_reply_never_logged_or_in_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", TEST_KEY)
    secret_prompt = "PRIVATE_USER_PROMPT_XYZ"
    secret_reply = "PRIVATE_MODEL_REPLY_ABC"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_ok_payload(content=secret_reply))

    caplog.set_level(logging.INFO, logger="llm")
    client = LLMClient(
        _make_config(),
        tmp_path / "usage.json",
        transport=httpx.MockTransport(handler),
    )
    res = client.complete([{"role": "user", "content": secret_prompt}])
    assert res.ok is True

    assert TEST_KEY not in caplog.text
    assert secret_prompt not in caplog.text
    assert secret_reply not in caplog.text
    assert "primary/model:free" in caplog.text


def test_fake_llm_simulates_outcomes_and_counts() -> None:
    kinds = ["auth", "credits", "rate_limited", "server", "timeout", "unavailable", "bad_reply", "budget"]
    fake = FakeLLM([*kinds, FakeLLM.fallback("backup reply"), "final"])

    for kind in kinds:
        res = fake.safe_complete([{"role": "user", "content": "hi"}])
        assert res.ok is False
        assert res.error_kind == kind

    fb = fake.complete([{"role": "user", "content": "hi"}])
    assert fb.ok is True
    assert fb.fallback_used is True
    assert fb.text == "backup reply"

    # Last outcome repeats.
    last1 = fake.complete([{"role": "user", "content": "hi"}])
    last2 = fake.complete([{"role": "user", "content": "hi"}])
    assert last1.text == "final"
    assert last2.text == "final"
    assert fake.call_count == len(kinds) + 3
