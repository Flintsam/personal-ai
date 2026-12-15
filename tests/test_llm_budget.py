"""Offline unit tests for shared.llm.budget and per-attempt LLMClient budgeting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from shared.llm import BudgetExceeded, DailyBudget, LLMClient, LLMConfig, LLMUnavailable, ServerError


def _config(budget: int = 3, max_retries: int = 2) -> LLMConfig:
    return LLMConfig(
        models=("primary/model:free",),
        api_key_env="TEST_OPENROUTER_KEY",
        daily_request_budget=budget,
        max_retries=max_retries,
        backoff_base_s=0.0,
        backoff_max_s=0.0,
    )


def test_budget_counts_retries_and_blocks_past_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", "sk-or-test-key")
    usage_path = tmp_path / "usage.json"
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return httpx.Response(500, json={"error": "retry me"})
        return httpx.Response(
            200,
            json={
                "model": "primary/model:free",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            },
        )

    client = LLMClient(
        _config(budget=3, max_retries=2),
        usage_path,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    res = client.complete([{"role": "user", "content": "hi"}])
    assert res.ok is True
    assert calls == 3
    assert client.budget.used() == 3
    assert client.budget.remaining() == 0

    # Further calls must raise BudgetExceeded without making any HTTP request.
    with pytest.raises(BudgetExceeded):
        client.complete([{"role": "user", "content": "blocked"}])
    assert calls == 3


def test_connect_error_does_not_consume_budget(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", "sk-or-test-key")
    usage_path = tmp_path / "usage.json"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    client = LLMClient(
        _config(budget=2),
        usage_path,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LLMUnavailable):
        client.complete([{"role": "user", "content": "hi"}])
    assert client.budget.used() == 0
    assert client.budget.remaining() == 2


def test_budget_mid_retry_stops_at_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", "sk-or-test-key")
    usage_path = tmp_path / "usage.json"
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500, json={"error": "fail"})

    client = LLMClient(
        _config(budget=2, max_retries=3),
        usage_path,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(BudgetExceeded):
        client.complete([{"role": "user", "content": "hi"}])
    assert calls == 2
    assert client.budget.used() == 2


def test_utc_day_rollover_corrupt_file_and_atomic_write(tmp_path: Path) -> None:
    usage_path = tmp_path / "usage.json"
    usage_path.write_text("{corrupt json", encoding="utf-8")

    clock = [datetime(2026, 5, 1, 23, 59, tzinfo=timezone.utc)]
    budget = DailyBudget(usage_path, limit=2, now=lambda: clock[0])

    assert budget.used() == 0
    assert budget.remaining() == 2
    budget.record()
    budget.record()
    assert budget.used() == 2
    with pytest.raises(BudgetExceeded):
        budget.check()

    # No leftover temp files in directory.
    assert [p.name for p in tmp_path.iterdir()] == ["usage.json"]

    # Advance past UTC midnight -> counter resets cleanly.
    clock[0] = clock[0] + timedelta(minutes=2)
    assert budget.used() == 0
    assert budget.remaining() == 2
    budget.check()


def test_exhausted_server_errors_still_counted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_OPENROUTER_KEY", "sk-or-test-key")
    usage_path = tmp_path / "usage.json"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"error": "bad gateway"})

    client = LLMClient(
        _config(budget=5, max_retries=1),
        usage_path,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    with pytest.raises(ServerError):
        client.complete([{"role": "user", "content": "hi"}])
    assert client.budget.used() == 2
