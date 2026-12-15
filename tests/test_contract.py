"""Contract compliance tests for specialists/dummy/server.py."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from specialists.dummy import server

LOCAL_HEADERS = {"X-Local-Client": "1"}


@pytest.fixture(autouse=True)
def reset_dummy_state(monkeypatch: pytest.MonkeyPatch):
    """Reset module-level specialist state and test env flags between tests."""
    with server._state_lock:
        server._state = "loading"
        server._load_started = False
    for key in ("DUMMY_LOAD_DELAY_S", "DUMMY_NEVER_READY", "DUMMY_IGNORE_SHUTDOWN"):
        monkeypatch.delenv(key, raising=False)
    yield
    with server._state_lock:
        server._state = "loading"
        server._load_started = False


def _wait_ready(client: TestClient, timeout_s: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get("/status")
        if resp.status_code == 200 and resp.json().get("state") == "ready":
            return
        time.sleep(0.02)
    raise AssertionError("dummy specialist did not reach 'ready' state in time")


def test_status_schema_without_local_header() -> None:
    client = TestClient(server.app)
    resp = client.get("/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "name": "dummy",
        "display_name": "Dummy",
        "state": "loading",
        "model": "dummy",
    }


def test_resolve_display_name() -> None:
    assert server.resolve_display_name({"name": "dummy", "display_name": "Dummy"}) == "Dummy"
    assert server.resolve_display_name({"name": "dummy"}) == "dummy"
    assert server.resolve_display_name({"name": "dummy", "display_name": ""}) == "dummy"
    assert server.resolve_display_name({"name": "dummy", "display_name": 123}) == "dummy"


def test_post_requires_local_client_header() -> None:
    client = TestClient(server.app)
    for path, body in (
        ("/load", None),
        ("/chat", {"message": "hello"}),
        ("/shutdown", None),
    ):
        resp = client.post(path, json=body) if body is not None else client.post(path)
        assert resp.status_code == 403
        data = resp.json()
        assert data["error"]["code"] == "forbidden"
        assert isinstance(data["error"]["message"], str)


def test_load_is_async_and_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUMMY_LOAD_DELAY_S", "0.15")
    client = TestClient(server.app)

    first = client.post("/load", headers=LOCAL_HEADERS)
    assert first.status_code == 200
    assert first.json()["state"] == "loading"

    # Second call while loading must succeed safely without resetting progress.
    second = client.post("/load", headers=LOCAL_HEADERS)
    assert second.status_code == 200
    assert second.json()["state"] in {"loading", "ready"}

    _wait_ready(client)
    third = client.post("/load", headers=LOCAL_HEADERS)
    assert third.status_code == 200
    assert third.json()["state"] == "ready"


def test_chat_rejects_when_not_ready_or_busy() -> None:
    client = TestClient(server.app)

    resp_loading = client.post("/chat", headers=LOCAL_HEADERS, json={"message": "hi"})
    assert resp_loading.status_code == 409
    assert resp_loading.json()["error"]["code"] == "not_ready"

    with server._state_lock:
        server._state = "busy"
    resp_busy = client.post("/chat", headers=LOCAL_HEADERS, json={"message": "hi"})
    assert resp_busy.status_code == 409
    assert resp_busy.json()["error"]["code"] == "busy"


def test_chat_success_and_untrusted_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUMMY_LOAD_DELAY_S", "0")
    client = TestClient(server.app)
    client.post("/load", headers=LOCAL_HEADERS)
    _wait_ready(client)

    secret_msg = "UNIQUE_SECRET_MESSAGE_12345"
    secret_ctx = "UNIQUE_UNTRUSTED_CONTEXT_67890"
    resp = client.post(
        "/chat",
        headers=LOCAL_HEADERS,
        json={
            "message": secret_msg,
            "context": [{"type": "screen", "text": secret_ctx, "untrusted": True}],
        },
    )
    assert resp.status_code == 200
    assert isinstance(resp.json().get("reply"), str)

    # Contract logging rule: never log message or context text.
    log_path = server.REPO_ROOT / "logs" / "dummy.log"
    if log_path.exists():
        log_text = log_path.read_text(encoding="utf-8")
        assert secret_msg not in log_text
        assert secret_ctx not in log_text


@pytest.mark.parametrize(
    "payload",
    [
        {"message": ""},
        {"message": "   "},
        {"message": "hi", "context": [{"type": "email", "text": "x"}]},
        {"message": "hi", "context": [{"type": "email", "text": "x", "untrusted": False}]},
        {"message": "hi", "context": [{"type": "email", "text": "x", "untrusted": "true"}]},
        {"message": "hi", "context": [{"type": " ", "text": "x", "untrusted": True}]},
    ],
)
def test_chat_validation_uses_bad_request_envelope(
    monkeypatch: pytest.MonkeyPatch, payload: dict
) -> None:
    monkeypatch.setenv("DUMMY_LOAD_DELAY_S", "0")
    client = TestClient(server.app)
    client.post("/load", headers=LOCAL_HEADERS)
    _wait_ready(client)

    resp = client.post("/chat", headers=LOCAL_HEADERS, json=payload)
    assert resp.status_code == 422
    data = resp.json()
    assert data["error"]["code"] == "bad_request"
    assert isinstance(data["error"]["message"], str)


def test_not_found_uses_standard_error_envelope() -> None:
    client = TestClient(server.app)
    resp = client.get("/does-not-exist")
    assert resp.status_code == 404
    data = resp.json()
    assert data["error"]["code"] == "not_found"
    assert isinstance(data["error"]["message"], str)


def test_shutdown_ignored_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUMMY_IGNORE_SHUTDOWN", "1")
    client = TestClient(server.app)
    resp = client.post("/shutdown", headers=LOCAL_HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
