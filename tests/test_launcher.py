"""Lifecycle and resilience tests for base/launcher.py."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time

import psutil
import pytest

from base import launcher


@pytest.fixture(autouse=True)
def cleanup_specialists():
    """Ensure no specialist process or stale running.json remains after each test."""
    yield
    try:
        launcher.stop_all()
    except launcher.LauncherError:
        pass


def test_start_status_stop_and_switch() -> None:
    started = launcher.start("dummy", env_overrides={"DUMMY_LOAD_DELAY_S": "0.05"})
    assert started["name"] == "dummy"
    assert started["state"] == "ready"
    assert started["port"] == 8701

    st = launcher.status()
    assert st["dummy"]["running"] is True
    assert st["dummy"]["state"] == "ready"
    assert isinstance(st["dummy"]["pid"], int)

    switched = launcher.switch("dummy", env_overrides={"DUMMY_LOAD_DELAY_S": "0.05"})
    assert switched["state"] == "ready"

    stopped = launcher.stop("dummy")
    assert stopped["stopped"] is True
    # Why: a normal stop must succeed via the polite /shutdown, not the force-kill fallback.
    assert stopped["forced"] is False
    assert launcher._is_port_free(8701)
    assert launcher.status()["dummy"]["running"] is False


def test_start_refuses_when_other_specialist_running(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_status = {
        "dummy": {"running": False, "pid": None, "port": 8701, "state": "stopped", "model": "dummy"},
        "other": {"running": True, "pid": 99999, "port": 8702, "state": "ready", "model": "other"},
    }
    monkeypatch.setattr(launcher, "status", lambda: fake_status)

    with pytest.raises(launcher.LauncherError, match="switch"):
        launcher.start("dummy")


def test_port_based_discovery_and_stop_all_without_running_json() -> None:
    launcher.start("dummy", env_overrides={"DUMMY_LOAD_DELAY_S": "0.05"})
    if launcher.RUNNING_PATH.exists():
        launcher.RUNNING_PATH.unlink()

    st = launcher.status()
    assert st["dummy"]["running"] is True
    assert st["dummy"]["state"] == "ready"

    res = launcher.stop_all()
    assert "dummy" in res["stopped"]
    assert launcher._is_port_free(8701)


def test_missing_or_corrupt_running_json_does_not_crash() -> None:
    launcher.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    launcher.RUNNING_PATH.write_text("{corrupt json!!!", encoding="utf-8")

    st = launcher.status()
    assert "dummy" in st
    assert st["dummy"]["running"] is False

    res = launcher.stop_all()
    assert "dummy" in res["stopped"]


def test_runtime_dir_creation_for_memory_and_knowledge() -> None:
    spec_dir = launcher.REPO_ROOT / "specialists" / "dummy"
    for sub in ("memory", "knowledge"):
        target = spec_dir / sub
        if target.exists():
            shutil.rmtree(target)

    launcher.start("dummy", env_overrides={"DUMMY_LOAD_DELAY_S": "0.05"})
    assert (spec_dir / "memory").is_dir()
    assert (spec_dir / "knowledge").is_dir()
    assert launcher.LOGS_DIR.is_dir()
    launcher.stop("dummy")


def test_start_fails_when_port_in_use() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 8701))
        sock.listen(1)

        with pytest.raises(launcher.LauncherError, match="already in use"):
            launcher.start("dummy")


def test_never_ready_times_out_and_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    orig_info = launcher._get_spec_info

    def short_timeout_info(name: str) -> dict:
        info = orig_info(name)
        info["load_timeout_s"] = 0.5
        return info

    monkeypatch.setattr(launcher, "_get_spec_info", short_timeout_info)

    with pytest.raises(launcher.LauncherError, match="Timed out"):
        launcher.start("dummy", env_overrides={"DUMMY_NEVER_READY": "1"})

    assert launcher._is_port_free(8701)
    assert launcher.status()["dummy"]["running"] is False


def test_ignore_shutdown_triggers_force_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    orig_info = launcher._get_spec_info

    def short_stop_info(name: str) -> dict:
        info = orig_info(name)
        info["stop_timeout_s"] = 0.4
        return info

    monkeypatch.setattr(launcher, "_get_spec_info", short_stop_info)

    launcher.start(
        "dummy",
        env_overrides={"DUMMY_LOAD_DELAY_S": "0.05", "DUMMY_IGNORE_SHUTDOWN": "1"},
    )
    res = launcher.stop("dummy")
    assert res["stopped"] is True
    assert res["forced"] is True
    assert launcher._is_port_free(8701)


def test_stale_running_json_never_kills_mismatched_create_time() -> None:
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    try:
        launcher.LOGS_DIR.mkdir(parents=True, exist_ok=True)
        launcher.RUNNING_PATH.write_text(
            json.dumps(
                {
                    "dummy": {
                        "pid": sleeper.pid,
                        # Intentionally wrong create_time to simulate PID reuse.
                        "create_time": 1.0,
                        "port": 8701,
                    }
                }
            ),
            encoding="utf-8",
        )

        res = launcher.stop("dummy")
        assert res["stopped"] is True
        assert psutil.Process(sleeper.pid).is_running()
        assert "dummy" not in launcher._load_running()
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=5)
